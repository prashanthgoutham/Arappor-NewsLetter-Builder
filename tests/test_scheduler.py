from datetime import date, datetime

from arappor import scheduler
from arappor.normalize import IST


def test_last_day_feb_and_dec():
    days = [1, 15, "last"]
    assert scheduler.is_scan_day(date(2027, 2, 28), days)
    assert scheduler.is_scan_day(date(2028, 2, 29), days)
    assert not scheduler.is_scan_day(date(2028, 2, 28), days)
    assert scheduler.is_scan_day(date(2026, 12, 31), days)
    assert scheduler.is_scan_day(date(2026, 12, 15), days)
    assert not scheduler.is_scan_day(date(2026, 12, 16), days)


def test_day_31_in_30_day_month():
    assert scheduler.is_scan_day(date(2026, 11, 30), [31])
    assert scheduler.is_scan_day(date(2027, 2, 28), [30])
    assert not scheduler.is_scan_day(date(2026, 11, 29), [31])


def test_install_builds_expected_schtasks_args(cfg, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(scheduler, "_run", lambda args: calls.append(args) or (0, "SUCCESS"))
    monkeypatch.setattr(scheduler, "_to_local", lambda hhmm, tz: hhmm)  # machine timezone independent
    cfg.root = tmp_path
    cfg.schedule.times = ["06:30", "18:00"]
    names = scheduler.install(cfg)
    assert names == ["ArapporNewsletter-Scan-0630", "ArapporNewsletter-Scan-1800"]
    first = calls[0]
    assert first[:2] == ["schtasks", "/Create"]
    assert first[first.index("/TN") + 1] == "ArapporNewsletter-Scan-0630"
    assert first[first.index("/SC") + 1] == "DAILY" and first[first.index("/ST") + 1] == "06:30"
    assert "/F" in first
    tr = first[first.index("/TR") + 1]
    assert tr.startswith('"') and tr.endswith('run-scheduled-scan.cmd"')  # quoted: the project path has spaces
    wrapper = (tmp_path / "data" / "run-scheduled-scan.cmd").read_text(encoding="utf-8")
    assert "arappor.exe" in wrapper and "scan --scheduled" in wrapper and str(tmp_path) in wrapper
    assert "data\\logs" in wrapper


def test_gate_skips_off_days_and_notes_issue_due(cfg, conn):
    go, note = scheduler.scheduled_gate(cfg, conn, now=datetime(2026, 11, 3, 6, 30, tzinfo=IST))
    assert go is False and "not a scan day" in note
    cfg.schedule.days = [1, "last"]
    go, note = scheduler.scheduled_gate(cfg, conn, now=datetime(2026, 11, 30, 6, 30, tzinfo=IST))
    assert go is True and "November issue is due" in note and "/arappor-newsletter" in note
