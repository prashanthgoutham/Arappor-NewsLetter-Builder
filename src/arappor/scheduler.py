"""Scheduled scans with Windows Task Scheduler.

One daily task per configured time runs `arappor scan --scheduled`; the scan itself checks schedule.yaml's
days, so editing the days needs no reinstall (editing the times does: run `arappor schedule install`).
"""
from __future__ import annotations

import calendar
import subprocess
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from .normalize import IST

PREFIX = "ArapporNewsletter-Scan-"


def _last_day(d: date) -> int:
    return calendar.monthrange(d.year, d.month)[1]


def is_scan_day(d: date, days: list) -> bool:
    last = _last_day(d)
    for day in days:
        if day == "last" and d.day == last:
            return True
        if isinstance(day, int) and min(day, last) == d.day:
            return True
    return False


def scheduled_gate(cfg, conn, now: datetime | None = None) -> tuple[bool, str]:
    now = now or datetime.now(IST)
    today = now.astimezone(IST).date()
    if not is_scan_day(today, cfg.schedule.days):
        return False, f"{today.isoformat()} is not a scan day in config/schedule.yaml; nothing to do."
    note = f"Scheduled scan for {today.isoformat()}."
    if today.day == _last_day(today):
        month_name = calendar.month_name[today.month]
        note += (f" {month_name} issue is due — run /arappor-newsletter in Claude Code to build it "
                 f"(the scan just collected the month's final items).")
    return True, note


def _to_local(hhmm: str, tz: str) -> str:
    """Convert HH:MM in the configured timezone to this computer's local time (what schtasks expects)."""
    h, m = map(int, hhmm.split(":"))
    src = datetime.combine(datetime.now(ZoneInfo(tz)).date(), time(h, m), tzinfo=ZoneInfo(tz))
    return src.astimezone().strftime("%H:%M")


def _run(args: list[str]) -> tuple[int, str]:
    r = subprocess.run(args, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def _wrapper(cfg) -> Path:
    root = Path(cfg.root).resolve()
    exe = root / ".venv" / "Scripts" / "arappor.exe"
    logs = root / "data" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = root / "data" / "run-scheduled-scan.cmd"
    path.write_text(
        "@echo off\r\n"
        f'cd /d "{root}"\r\n'
        "set PYTHONIOENCODING=utf-8\r\n"
        f'"{exe}" scan --scheduled >> "{logs}\\scheduled-scan.log" 2>&1\r\n',
        encoding="utf-8")
    return path


def install(cfg) -> list[str]:
    wrapper = _wrapper(cfg)
    names = []
    for t in cfg.schedule.times:
        name = PREFIX + t.replace(":", "")
        code, out = _run(["schtasks", "/Create", "/TN", name, "/TR", f'"{wrapper}"', "/SC", "DAILY",
                          "/ST", _to_local(t, cfg.schedule.timezone), "/F"])
        if code != 0:
            raise RuntimeError(f"schtasks could not create {name}: {out}")
        names.append(name)
    return names


def _existing() -> list[str]:
    code, out = _run(["schtasks", "/Query", "/FO", "CSV", "/NH"])
    if code != 0:
        return []
    return sorted({line.split(",")[0].strip('"').lstrip("\\") for line in out.splitlines()
                   if line.split(",")[0].strip('"').lstrip("\\").startswith(PREFIX)})


def remove() -> list[str]:
    removed = []
    for name in _existing():
        if _run(["schtasks", "/Delete", "/TN", name, "/F"])[0] == 0:
            removed.append(name)
    return removed


def show() -> str:
    names = _existing()
    if not names:
        return "No scheduled scans installed (arappor schedule install)."
    return "\n\n".join(_run(["schtasks", "/Query", "/TN", n, "/FO", "LIST"])[1] for n in names)
