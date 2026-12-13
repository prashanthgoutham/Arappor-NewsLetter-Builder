from datetime import datetime

import httpx
import pytest

from arappor import scan
from arappor.config import SourceConfig
from arappor.connectors import REGISTRY
from arappor.http import PoliteClient
from arappor.models import FetchResult, Item
from arappor.normalize import IST

T0 = datetime(2026, 11, 10, 9, 0, tzinfo=IST)


def art(title, url, desc="", **raw):
    return Item(kind="article", source_id="x", url=url, title=title, published_at=T0, description=desc,
                publication="Pub", via="rss", raw=raw)


@pytest.fixture
def fakes(monkeypatch):
    state = {"ok": [], "boom": False}

    def ok(src, since, until, ctx):
        state.setdefault("calls", []).append((src.id, since, until))
        return FetchResult(src.id, "ok", list(state["ok"]))

    def boom(src, since, until, ctx):
        raise RuntimeError("connection reset token=abc123")

    def unavailable(src, since, until, ctx):
        return FetchResult(src.id, "unavailable", message="META_PAGE_TOKEN not set")

    monkeypatch.setitem(REGISTRY, "fake_ok", ok)
    monkeypatch.setitem(REGISTRY, "fake_boom", boom)
    monkeypatch.setitem(REGISTRY, "fake_unavail", unavailable)
    return state


def _cfg(cfg, *sources):
    cfg.sources = list(sources)
    return cfg


def src(id, mech, **kw):
    return SourceConfig(id=id, name=id, kind=kw.pop("kind", "news"), mechanism=mech, **kw)


def test_rescan_does_not_duplicate(cfg, conn, fakes):
    fakes["ok"] = [art("Arappor flags STP tender in Chennai", "https://a.in/1?utm_source=x")]
    c = _cfg(cfg, src("s1", "fake_ok"))
    out1 = scan.run_scan(c, conn, PoliteClient(), until=T0.replace(day=12))
    out2 = scan.run_scan(c, conn, PoliteClient(), until=T0.replace(day=13))
    assert out1[0].new == 1 and out2[0].new == 0
    assert conn.execute("select count(*) from articles").fetchone()[0] == 1
    assert conn.execute("select canonical_url from articles").fetchone()[0] == "https://a.in/1"


def test_failed_source_keeps_last_success_and_others_continue(cfg, conn, fakes):
    fakes["ok"] = [art("Arappor RTI reply", "https://a.in/2")]
    c = _cfg(cfg, src("good", "fake_ok"), src("bad", "fake_boom"))
    conn.execute("insert into sources(id,last_success_at) values('bad','2026-11-01T00:00:00+05:30')")
    out = {o.source_id: o for o in scan.run_scan(c, conn, PoliteClient(), until=T0)}
    assert out["good"].status == "ok" and out["bad"].status == "failed"
    row = conn.execute("select last_success_at,status from sources where id='bad'").fetchone()
    assert row["last_success_at"] == "2026-11-01T00:00:00+05:30" and row["status"] == "failed"
    assert conn.execute("select last_success_at from sources where id='good'").fetchone()[0] == T0.isoformat()


def test_incremental_since_uses_last_success_minus_overlap(cfg, conn, fakes):
    c = _cfg(cfg, src("s1", "fake_ok"))
    conn.execute("insert into sources(id,last_success_at) values('s1','2026-11-05T06:30:00+05:30')")
    scan.run_scan(c, conn, PoliteClient(), until=T0)
    _, since, until = fakes["calls"][-1]
    assert since.isoformat() == "2026-11-04T06:30:00+05:30" and until == T0


def test_unavailable_is_recorded_as_unavailable_not_ok(cfg, conn, fakes):
    c = _cfg(cfg, src("fb", "fake_unavail"))
    out = scan.run_scan(c, conn, PoliteClient(), until=T0)
    assert out[0].status == "unavailable"
    row = conn.execute("select status,last_success_at,last_error from sources where id='fb'").fetchone()
    assert row["status"] == "unavailable" and row["last_success_at"] is None and "META_PAGE_TOKEN" in row["last_error"]


def test_relevance_filter_keywords_vs_none(cfg, conn, fakes):
    fakes["ok"] = [
        art("Sewage overflow in Velachery, Chennai", "https://a.in/3"),     # topic + location
        art("Sewage plant opens in Pune", "https://a.in/4"),                # topic, no TN location
        art("Cricket team wins", "https://a.in/5"),                          # nothing
        art("அறப்போர் இயக்கம் புகார்", "https://a.in/6"),                  # Arappor (Tamil)
    ]
    c = _cfg(cfg, src("national", "fake_ok"))
    scan.run_scan(c, conn, PoliteClient(), until=T0)
    rel = {r["canonical_url"]: r["relevant"] for r in conn.execute("select canonical_url, relevant from articles")}
    assert rel == {"https://a.in/3": 1, "https://a.in/4": 0, "https://a.in/5": 0, "https://a.in/6": 1}
    # a regional feed does not need a place name; an unfiltered (Arappor) source keeps everything
    fakes["ok"] = [art("Sewage plant tender delayed", "https://a.in/7"), art("Office open day", "https://a.in/8")]
    c = _cfg(cfg, src("regional", "fake_ok", params={"regional": True}), src("own", "fake_ok", kind="arappor", filter="none"))
    scan.run_scan(c, conn, PoliteClient(), until=T0)
    rel = {r["canonical_url"]: r["relevant"] for r in conn.execute("select canonical_url, relevant from articles")}
    assert rel["https://a.in/7"] == 1 and rel["https://a.in/8"] == 1


def test_gnews_items_resolved_once_within_budget(cfg, conn, fakes):
    calls = []

    def resolver(u):
        calls.append(u)
        return ("https://pub.in/story-" + u[-1], "resolved")

    items = [art("Arappor story " + n, "https://news.google.com/rss/articles/" + n, google_url="https://news.google.com/rss/articles/" + n,
                 query_arappor=True, query_topics=[], canonical_status="pending") for n in "123"]
    for i in items:
        i.via = "gnews"
    fakes["ok"] = items
    c = _cfg(cfg, src("g", "fake_ok"))
    scan.run_scan(c, conn, PoliteClient(), until=T0, resolver=resolver, resolve_budget=2)
    rows = {r["alt_url"][-1]: r for r in conn.execute("select * from articles")}
    assert rows["1"]["canonical_url"] == "https://pub.in/story-1" and rows["1"]["canonical_status"] == "resolved"
    assert rows["3"]["canonical_status"] == "unresolved" and rows["3"]["canonical_url"].startswith("https://news.google.com/")
    scan.run_scan(c, conn, PoliteClient(), until=T0.replace(day=11), resolver=resolver, resolve_budget=5)
    assert len(calls) == 2  # already-stored Google links are not decoded again


def test_no_write_lock_held_while_resolving_links(cfg, conn, fakes):
    """Decoding a Google News link takes ~1.5 s; other commands must be able to use the database meanwhile."""
    seen = []

    def resolver(u):
        seen.append(conn.in_transaction)
        return ("https://pub.in/story-" + u[-1], "resolved")

    items = [art("Arappor story " + n, "https://news.google.com/rss/articles/" + n, google_url="https://news.google.com/rss/articles/" + n,
                 query_arappor=True, query_topics=[], canonical_status="pending") for n in "12"]
    for i in items:
        i.via = "gnews"
    fakes["ok"] = items
    scan.run_scan(_cfg(cfg, src("g", "fake_ok")), conn, PoliteClient(), until=T0, resolver=resolver, resolve_budget=5)
    assert seen == [False, False]


def test_secrets_redacted_in_scan_runs(cfg, conn, fakes):
    c = _cfg(cfg, src("bad", "fake_boom"))
    scan.run_scan(c, conn, PoliteClient(), until=T0)
    msg = conn.execute("select message from scan_runs").fetchone()[0]
    assert "abc123" not in msg and "token=***" in msg


def test_enrich_skips_robots_disallowed_and_no_fetch_sources(cfg, conn):
    cfg.sources = [src("open", "rss"), src("closed", "rss", fetch_pages=False)]
    cfg.no_fetch_domains = ["thenewsminute.com"]
    for i, (sid, url) in enumerate([("open", "https://ok.in/a"), ("open", "https://ok.in/private/b"),
                                    ("closed", "https://ok.in/c"), ("open", "https://www.thenewsminute.com/d")]):
        conn.execute("insert into articles(source_id,url,canonical_url,title,relevant,canonical_status) values(?,?,?,?,1,'resolved')",
                     (sid, url, url, f"t{i}"))
    fetched = []

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        fetched.append(str(req.url))
        return httpx.Response(200, text='<meta property="og:description" content="Desc here">'
                                        '<meta name="author" content="A. Reporter">')

    client = PoliteClient()
    client._client = httpx.Client(transport=httpx.MockTransport(handler))
    client._sleep = lambda s: None
    n = scan.enrich(conn, cfg, client)
    assert fetched == ["https://ok.in/a"] and n == 1
    row = conn.execute("select description, author from articles where canonical_url='https://ok.in/a'").fetchone()
    assert row["description"] == "Desc here" and row["author"] == "A. Reporter"
