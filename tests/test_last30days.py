import json
import subprocess
from datetime import datetime

from arappor.connectors import REGISTRY, Ctx
from arappor.connectors import last30days as l30
from arappor.http import PoliteClient
from arappor.normalize import IST

from .conftest import FIXTURES

WIDE = (datetime(2000, 1, 1, tzinfo=IST), datetime(2100, 1, 1, tzinfo=IST))


def test_parse_report_x_items():
    data = json.loads((FIXTURES / "last30days_report.json").read_text(encoding="utf-8"))
    items = l30.parse_report(data, source_id="last30days-x", official=["Arappor", "JayaramArappor"])
    x = [i for i in items if i.platform == "x"]
    assert len(x) == 15
    first = x[0]
    assert first.url.startswith("https://x.com/") and first.kind == "social"
    assert first.published_at.isoformat() == "2026-11-27T12:00:00+05:30"
    assert first.account == "Arappor" and first.raw["official"] is True
    assert first.engagement["likes"] == 692
    assert first.language == "ta"
    assert first.linked_urls == ["https://t.co/bJhyvSTIr3"]
    assert any(i.platform == "youtube" for i in items)
    assert any(i.raw["official"] is False for i in x)


def test_parse_raw_profile_shape():
    data = json.loads((FIXTURES / "last30days_report.json").read_text(encoding="utf-8"))
    raw = data["reports"][0]["report"]  # --json-profile=raw prints the report itself
    assert len(l30.parse_report(raw, source_id="s", official=[])) >= 15


def test_failure_is_reported_not_raised(cfg, monkeypatch):
    def fake_run(*a, **k):
        return subprocess.CompletedProcess(a, 2, stdout="", stderr="error: --plan is required for named entities token=abc123")

    monkeypatch.setattr(l30.subprocess, "run", fake_run)
    monkeypatch.setattr(l30, "_script", lambda: l30.Path(__file__))
    res = REGISTRY["last30days"](cfg.source("last30days-x"), *WIDE, Ctx(client=PoliteClient(), config=cfg))
    assert res.status == "failed"
    assert "exit 2" in res.message and "abc123" not in res.message


def test_missing_skill_is_unavailable(cfg, monkeypatch):
    monkeypatch.setattr(l30, "_script", lambda: None)
    res = REGISTRY["last30days"](cfg.source("last30days-x"), *WIDE, Ctx(client=PoliteClient(), config=cfg))
    assert res.status == "unavailable"


def _run_with(cfg, monkeypatch, errors):
    report = {"range_from": "2026-11-01", "range_to": "2026-11-30",
              "items_by_source": {"x": [{"url": "https://x.com/Arappor/status/1", "author": "Arappor",
                                         "published_at": "2026-11-20", "title": "post", "body": "post"}]},
              "source_status": {"x": {"state": "ok", "items_returned": 1}}, "errors_by_source": errors}
    monkeypatch.setattr(l30.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=json.dumps(report), stderr=""))
    monkeypatch.setattr(l30, "_script", lambda: l30.Path(__file__))
    since, until = datetime(2026, 11, 10, tzinfo=IST), datetime(2026, 11, 30, tzinfo=IST)
    return REGISTRY["last30days"](cfg.source("last30days-x"), since, until, Ctx(client=PoliteClient(), config=cfg))


def test_errors_from_sources_we_do_not_use_do_not_make_the_scan_partial(cfg, monkeypatch):
    res = _run_with(cfg, monkeypatch, {"reddit": "403 blocked", "web": "no API key"})
    assert res.status == "ok" and len(res.items) == 1
    assert "reddit: 403 blocked" in res.message  # still reported


def test_errors_from_a_platform_we_collect_make_the_scan_partial(cfg, monkeypatch):
    assert _run_with(cfg, monkeypatch, {"x": "rate limited"}).status == "partial"
