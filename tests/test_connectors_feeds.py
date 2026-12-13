from datetime import datetime

import httpx
import pytest

from arappor.config import Keywords, SourceConfig
from arappor.connectors import Ctx, REGISTRY
from arappor.connectors import gnews
from arappor.http import PoliteClient
from arappor.normalize import IST

from .conftest import FIXTURES


def _ctx(cfg, handler):
    c = PoliteClient()
    c._client = httpx.Client(transport=httpx.MockTransport(handler))
    c._sleep = lambda s: None
    return Ctx(client=c, config=cfg)


def _serve(path):
    data = path.read_bytes()
    return lambda req: httpx.Response(200, content=data)


WIDE = (datetime(2000, 1, 1, tzinfo=IST), datetime(2100, 1, 1, tzinfo=IST))


def test_rss_parses_hindu_fixture(cfg):
    src = cfg.source("hindu-chennai")
    res = REGISTRY["rss"](src, *WIDE, _ctx(cfg, _serve(FIXTURES / "feed_hindu_chennai.xml")))
    # a feed holds only its latest entries: asking for 2000 onwards can't be fully answered
    assert res.status == "partial" and "only reaches back to" in res.message
    assert len(res.items) == 60
    first = res.items[0]
    assert first.kind == "article" and first.title and first.url.startswith("https://www.thehindu.com/")
    assert first.published_at.utcoffset().total_seconds() == 19800
    assert first.image_url.startswith("https://")
    assert first.publication == "The Hindu"
    assert first.via == "rss"


def test_rss_filters_by_window(cfg):
    src = cfg.source("hindu-chennai")
    since = datetime(2026, 12, 13, 12, 0, tzinfo=IST)
    until = datetime(2026, 12, 13, 18, 0, tzinfo=IST)
    res = REGISTRY["rss"](src, since, until, _ctx(cfg, _serve(FIXTURES / "feed_hindu_chennai.xml")))
    assert res.items, "fixture should contain items in this window"
    assert all(since <= i.published_at < until for i in res.items)
    assert len(res.items) < 60
    assert res.status == "ok"  # the feed reaches back past `since`


def test_rss_http_error_is_failed(cfg):
    src = cfg.source("hindu-chennai")
    res = REGISTRY["rss"](src, *WIDE, _ctx(cfg, lambda r: httpx.Response(404)))
    assert res.status == "failed" and "404" in res.message


def test_gnews_publication_from_source_tag(cfg, monkeypatch):
    monkeypatch.setattr(gnews, "build_queries", lambda *a, **k: [gnews.Query("q", topic=None, arappor=True)])
    src = cfg.source("gnews-any-en")
    res = REGISTRY["gnews"](src, *WIDE, _ctx(cfg, _serve(FIXTURES / "feed_gnews_all.xml")))
    assert res.status == "ok"
    first = res.items[0]
    assert first.publication == "The New Indian Express"
    assert not first.title.endswith("The New Indian Express")  # " - Publisher" suffix stripped
    assert first.raw["google_url"].startswith("https://news.google.com/")
    assert first.raw["query_arappor"] is True


def test_gnews_build_queries_chunks_terms():
    kw = Keywords(topics={"t": [f"term{i}" for i in range(20)]}, locations=["Chennai"], arappor_names=["Arappor"])
    qs = gnews.build_queries(["thehindu.com"], kw, datetime(2026, 11, 1, tzinfo=IST), datetime(2026, 12, 1, tzinfo=IST), "en")
    topic_qs = [q for q in qs if q.topic == "t"]
    assert len(topic_qs) == 3
    for q in qs:
        assert "site:thehindu.com" in q.text
        assert "after:2026-11-01" in q.text and "before:2026-12-02" in q.text
    assert any(q.arappor and "Arappor" in q.text for q in qs)


def test_gnews_tamil_terms_and_params(cfg):
    kw = Keywords(topics={"t": ["corruption", "ஊழல்"]}, locations=["Chennai", "சென்னை"], arappor_names=["Arappor", "அறப்போர்"])
    qs = gnews.build_queries(["dinamani.com"], kw, *WIDE, "ta")
    text = " ".join(q.text for q in qs)
    assert "ஊழல்" in text and "corruption" not in text and "அறப்போர்" in text
    assert "hl=ta&gl=IN&ceid=IN:ta" in gnews.search_url("x", "ta")
    assert "hl=en-IN&gl=IN&ceid=IN:en" in gnews.search_url("x", "en")


def test_gnews_unresolved_kept(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("decoder down")

    monkeypatch.setattr(gnews, "gnewsdecoder", boom)
    url, status = gnews.resolve("https://news.google.com/rss/articles/XYZ")
    assert url == "https://news.google.com/rss/articles/XYZ"
    assert status == "unresolved"


def test_gnews_resolve_success(monkeypatch):
    monkeypatch.setattr(gnews, "gnewsdecoder", lambda u, **k: {"success": True, "decoded_url": "https://pub.in/a"})
    assert gnews.resolve("https://news.google.com/rss/articles/XYZ") == ("https://pub.in/a", "resolved")


def test_gnews_decoder_waits_for_the_google_news_rate_limit(monkeypatch):
    calls = []

    class Client:
        def wait(self, host):
            calls.append(("wait", host))

    monkeypatch.setattr(gnews, "gnewsdecoder", lambda u, **k: calls.append(("decode", u)) or
                        {"success": True, "decoded_url": "https://pub.in/a"})
    resolve = gnews.resolver_for(Client())
    resolve("https://news.google.com/rss/articles/A")
    resolve("https://news.google.com/rss/articles/B")
    assert calls == [("wait", "news.google.com"), ("decode", "https://news.google.com/rss/articles/A"),
                     ("wait", "news.google.com"), ("decode", "https://news.google.com/rss/articles/B")]


def test_polite_client_wait_spaces_requests_per_host():
    from arappor.http import PoliteClient
    c = PoliteClient(min_interval={"news.google.com": 2.0})
    clock = [100.0]
    slept = []
    c._now = lambda: clock[0]
    c._sleep = lambda s: slept.append(s)
    c.wait("news.google.com")
    clock[0] += 0.5
    c.wait("news.google.com")
    assert slept == [1.5]


def _rss(n, prefix):
    items = "".join(
        f"<item><title>Arappor story {prefix}{i} - DT Next</title><link>https://news.google.com/rss/articles/{prefix}{i}</link>"
        f"<pubDate>Sun, 15 Nov 2026 06:00:00 GMT</pubDate><source url=\"https://www.dtnext.in\">DT Next</source></item>"
        for i in range(n))
    return f"<?xml version='1.0'?><rss version='2.0'><channel>{items}</channel></rss>".encode()


NOV = (datetime(2026, 11, 1, tzinfo=IST), datetime(2026, 11, 30, 23, 0, tzinfo=IST))
ARAPPOR_ONLY = SourceConfig(id="g", name="g", kind="news", mechanism="gnews",
                            params={"domains": ["dtnext.in"], "lang": "en", "arappor_only": True})


def test_gnews_splits_the_window_when_a_search_hits_the_100_result_cap(cfg):
    seen = []

    def handler(req):
        q = req.url.params["q"]
        seen.append(q)
        if "after:2026-11-01 before:2026-12-01" in q:
            return httpx.Response(200, content=_rss(100, "full"))
        return httpx.Response(200, content=_rss(3, f"w{len(seen)}-"))

    res = REGISTRY["gnews"](ARAPPOR_ONLY, *NOV, _ctx(cfg, handler))
    assert res.status == "ok"
    assert len(seen) == 3                       # the full month, then its two halves
    assert len(res.items) == 106


def test_gnews_reports_partial_when_even_one_day_is_capped(cfg):
    res = REGISTRY["gnews"](ARAPPOR_ONLY, *NOV, _ctx(cfg, lambda req: httpx.Response(200, content=_rss(100, "x"))))
    assert res.status == "partial" and "100-result cap" in res.message
