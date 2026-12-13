import httpx
import pytest

from arappor.http import FetchError, PoliteClient


def _client(handler, **kw):
    c = PoliteClient(**kw)
    c._client = httpx.Client(transport=httpx.MockTransport(handler))
    c._sleep = lambda s: None
    return c


def test_client_retries_then_raises():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(429)

    c = _client(handler, retries=3)
    with pytest.raises(FetchError):
        c.get("https://api.example.com/x")
    assert len(calls) == 3


def test_client_recovers_after_retry():
    seq = [500, 200]

    def handler(req):
        return httpx.Response(seq.pop(0), text="ok")

    c = _client(handler, retries=3)
    assert c.get("https://a.example.com/").text == "ok"


def test_client_respects_interval():
    slept = []
    clock = [100.0]
    c = _client(lambda r: httpx.Response(200), min_interval={"slow.example.com": 5.0})
    c._sleep = lambda s: (slept.append(s), clock.__setitem__(0, clock[0] + s))
    c._now = lambda: clock[0]
    c.get("https://slow.example.com/1")
    c.get("https://slow.example.com/2")
    assert slept and abs(sum(slept) - 5.0) < 1e-6


def test_client_sends_user_agent():
    seen = {}

    def handler(req):
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200)

    _client(handler).get("https://a.example.com/")
    assert seen["ua"].startswith("ArapporNewsletter/1.0")


def test_allowed_reads_robots():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200)

    c = _client(handler)
    assert c.allowed("https://site.example.com/news/a") is True
    assert c.allowed("https://site.example.com/private/a") is False
