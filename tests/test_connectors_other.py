from datetime import datetime

import httpx

from arappor.config import SourceConfig
from arappor.connectors import REGISTRY, Ctx
from arappor.http import PoliteClient
from arappor.normalize import IST

from .conftest import FIXTURES

WIDE = (datetime(2000, 1, 1, tzinfo=IST), datetime(2100, 1, 1, tzinfo=IST))


def _ctx(cfg, handler, calls=None):
    def wrapped(req):
        if calls is not None:
            calls.append(req)
        return handler(req)

    c = PoliteClient()
    c._client = httpx.Client(transport=httpx.MockTransport(wrapped))
    c._sleep = lambda s: None
    return Ctx(client=c, config=cfg)


def test_gdelt_parses_sample(cfg):
    data = (FIXTURES / "gdelt_sample.json").read_bytes()
    res = REGISTRY["gdelt"](cfg.source("gdelt-in"), *WIDE, _ctx(cfg, lambda r: httpx.Response(200, content=data)))
    assert res.status == "ok"
    assert len(res.items) == 7
    it = res.items[0]
    assert it.url.startswith("https://") and it.published_at.isoformat() == "2026-09-27T20:00:00+05:30"
    assert it.via == "gdelt" and it.publication == "newstodaynet.com"


def test_gdelt_429_returns_partial(cfg):
    data = (FIXTURES / "gdelt_sample.json").read_bytes()
    state = {"n": 0}

    def handler(req):
        state["n"] += 1
        return httpx.Response(200, content=data) if state["n"] == 1 else httpx.Response(429)

    res = REGISTRY["gdelt"](cfg.source("gdelt-in"), *WIDE, _ctx(cfg, handler))
    assert res.status == "partial"
    assert len(res.items) == 7
    assert "429" in res.message


def test_youtube_parses_sample_social_items(cfg):
    data = (FIXTURES / "youtube_sample.xml").read_bytes()
    res = REGISTRY["youtube_rss"](cfg.source("youtube-arappor"), *WIDE, _ctx(cfg, lambda r: httpx.Response(200, content=data)))
    # the feed holds only the latest 15 uploads, so a window reaching back to 2000 is honestly "partial"
    assert res.status == "partial" and "latest 15" in res.message
    assert len(res.items) == 15
    it = res.items[0]
    assert it.kind == "social" and it.platform == "youtube"
    assert it.url == "https://www.youtube.com/watch?v=WoDnpsL433o"
    assert it.image_url.startswith("https://i") and "WoDnpsL433o" in it.image_url
    assert it.language == "ta"


def test_meta_unavailable_without_token(cfg, monkeypatch):
    monkeypatch.delenv("META_PAGE_TOKEN", raising=False)
    calls = []
    res = REGISTRY["meta_facebook"](cfg.source("meta-facebook"), *WIDE, _ctx(cfg, lambda r: httpx.Response(200), calls))
    assert res.status == "unavailable"
    assert "META_PAGE_TOKEN" in res.message
    assert calls == []
    res = REGISTRY["meta_instagram"](cfg.source("meta-instagram"), *WIDE, _ctx(cfg, lambda r: httpx.Response(200), calls))
    assert res.status == "unavailable" and calls == []


def test_meta_facebook_pages_and_redacts(cfg, monkeypatch):
    monkeypatch.setenv("META_PAGE_TOKEN", "SECRETTOKEN123")
    monkeypatch.setenv("META_PAGE_ID", "999")

    def handler(req):
        if "after=" not in str(req.url):
            return httpx.Response(200, json={
                "data": [{"message": "Post one https://news.example.com/a", "created_time": "2026-11-03T10:00:00+0000",
                          "permalink_url": "https://www.facebook.com/Arappor/posts/1", "full_picture": "https://scontent/x.jpg"}],
                "paging": {"next": "https://graph.facebook.com/v21.0/999/posts?after=abc&access_token=SECRETTOKEN123"}})
        return httpx.Response(200, json={"data": [{"message": "Post two", "created_time": "2026-11-04T10:00:00+0000",
                                                    "permalink_url": "https://www.facebook.com/Arappor/posts/2"}]})

    res = REGISTRY["meta_facebook"](cfg.source("meta-facebook"), *WIDE, _ctx(cfg, handler))
    assert res.status == "ok" and len(res.items) == 2
    assert res.items[0].linked_urls == ["https://news.example.com/a"]
    assert "SECRETTOKEN123" not in repr(res)


def test_meta_error_redacts_token(cfg, monkeypatch):
    monkeypatch.setenv("META_PAGE_TOKEN", "SECRETTOKEN123")
    monkeypatch.setenv("META_PAGE_ID", "999")
    res = REGISTRY["meta_facebook"](cfg.source("meta-facebook"), *WIDE,
                                    _ctx(cfg, lambda r: httpx.Response(400, json={"error": {"message": "Invalid token SECRETTOKEN123"}})))
    assert res.status == "failed" and "SECRETTOKEN123" not in res.message


def test_notes_parses_and_reports_bad_line(cfg, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "2026-11.md").write_text(
        "# November\n"
        "- 2026-11-04 | Complaint to DVAC on STP tender | https://arappor.org/complaint-stp | Filed with documents\n"
        "- 2026-11-20 | Hearing attended at Madras HC | doc: WP 1234/2026\n"
        "- not a valid line\n",
        encoding="utf-8",
    )
    cfg.root = tmp_path
    res = REGISTRY["notes"](cfg.source("notes"), datetime(2026, 11, 1, tzinfo=IST), datetime(2026, 12, 1, tzinfo=IST),
                            _ctx(cfg, lambda r: httpx.Response(200)))
    assert len(res.items) == 2
    assert res.items[0].url == "https://arappor.org/complaint-stp"
    assert res.items[0].publication == "Arappor record" and res.items[0].via == "notes"
    assert res.items[1].url.startswith("arappor-record:") and "WP 1234/2026" in res.items[1].url
    assert res.status == "partial" and "not a valid line" in res.message


def _gdelt(n, prefix):
    import json
    return json.dumps({"articles": [{"url": f"https://www.dtnext.in/{prefix}{i}", "title": f"Story {prefix}{i}",
                                     "seendate": "20261115T060000Z", "domain": "dtnext.in", "language": "English"}
                                    for i in range(n)]}).encode()


def test_gdelt_splits_the_window_when_a_query_hits_the_250_cap(cfg):
    calls = []
    since, until = datetime(2026, 11, 1, tzinfo=IST), datetime(2026, 11, 30, 23, 0, tzinfo=IST)

    def handler(req):
        calls.append(req.url.params["startdatetime"])
        full = req.url.params["startdatetime"].startswith("20261031") and req.url.params["enddatetime"].startswith("20261130")
        return httpx.Response(200, content=_gdelt(250, "full") if full else _gdelt(2, f"c{len(calls)}-"))

    src = SourceConfig(id="gd", name="gd", kind="news", mechanism="gdelt", params={})
    cfg.keywords.topics = {}
    res = REGISTRY["gdelt"](src, since, until, _ctx(cfg, handler))
    assert res.status == "ok" and len(calls) == 3 and len(res.items) == 254


def test_gdelt_partial_when_a_single_day_is_still_capped(cfg):
    src = SourceConfig(id="gd", name="gd", kind="news", mechanism="gdelt", params={})
    cfg.keywords.topics = {}
    since, until = datetime(2026, 11, 1, tzinfo=IST), datetime(2026, 11, 30, 23, 0, tzinfo=IST)
    res = REGISTRY["gdelt"](src, since, until, _ctx(cfg, lambda req: httpx.Response(200, content=_gdelt(250, "x"))))
    assert res.status == "partial" and "250-result cap" in res.message
