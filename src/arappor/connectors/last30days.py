"""Social discovery through the last30days skill (github.com/mvanhorn/last30days-skill, MIT).

How it is called (verified against the installed v4.9 engine and its references, 2026-12-14):
- Entry point: ~/.claude/skills/last30days/scripts/last30days.py (needs Python 3.12+; we use this venv's 3.12).
- Command: last30days.py "<topic>" --emit=json --json-profile=raw --x-handle <handle> --plan -
- For named entities (Arappor) the engine REQUIRES a host-written query plan on stdin (`--plan -`), otherwise it
  exits 2 before any live probe ("LAW 7"). The plan lives in config/last30days-plan.json:
    {intent, freshness_mode, cluster_mode, subqueries: [{label, search_query, ranking_query, sources[], weight}]}
- Window: fixed to roughly the last 30 days (report range_from / range_to). There is no date flag in local mode,
  so scheduled scans at least every two weeks avoid gaps.
- Output (raw profile, also the shape cached in ~/.config/last30days/last-report.json under reports[0].report):
    items_by_source: {x|youtube|instagram|reddit|...: [{url, author, published_at (YYYY-MM-DD), title, body,
                      engagement{likes,reposts,replies|views}, ...}]}
    source_status:   {<source>: {state, items_returned, ...}}   errors_by_source: {<source>: message}
- X uses the vendored client with browser-cookie consent already configured on this machine; Instagram needs
  SCRAPECREATORS_API_KEY (otherwise it returns nothing, which is reported, not hidden).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from ..config import redact
from ..models import FetchResult, Item
from ..normalize import IST, parse_date
from . import in_window, register

PLATFORMS = ("x", "youtube", "instagram", "tiktok", "threads", "bluesky")
_URL = re.compile(r"https?://[^\s)>\]]+")
_TAMIL = re.compile(r"[஀-௿]")


def _script() -> Path | None:
    p = Path.home() / ".claude" / "skills" / "last30days" / "scripts" / "last30days.py"
    return p if p.exists() else None


def _report(data: dict) -> dict:
    if "reports" in data:
        return data["reports"][0].get("report", {})
    return data


def _date(value) -> datetime | None:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        y, m, d = map(int, value.split("-"))
        return datetime(y, m, d, 12, 0, tzinfo=IST)  # date-only: noon IST
    return parse_date(value)


def parse_report(data: dict, source_id: str, official: list[str]) -> list[Item]:
    rep = _report(data)
    officials = {o.lower() for o in official}
    items: list[Item] = []
    for platform, rows in (rep.get("items_by_source") or {}).items():
        if platform not in PLATFORMS:
            continue
        for r in rows or []:
            url = r.get("url") or ""
            if not url:
                continue
            body = r.get("body") or r.get("title") or ""
            author = r.get("author") or ""
            items.append(Item(
                kind="social", source_id=source_id, url=url, title=(r.get("title") or body)[:200],
                published_at=_date(r.get("published_at")), description=body, platform=platform, account=author,
                engagement=r.get("engagement") or {}, linked_urls=_URL.findall(body),
                language="ta" if _TAMIL.search(body) else "en", via="last30days",
                raw={"official": author.lower() in officials, "date_confidence": r.get("date_confidence", "")},
            ))
    return items


@register("last30days")
def fetch(source, since, until, ctx) -> FetchResult:
    script = _script()
    if script is None:
        return FetchResult(source.id, "unavailable", message="last30days skill not installed at ~/.claude/skills/last30days")
    if sys.version_info < (3, 12):
        return FetchResult(source.id, "unavailable", message="last30days needs Python 3.12+")
    plan_path = ctx.config.root / source.params.get("plan", "config/last30days-plan.json")
    plan = plan_path.read_text(encoding="utf-8") if plan_path.exists() else ""
    cmd = [sys.executable, str(script), source.params.get("topic", "Arappor Iyakkam"), "--emit=json",
           "--json-profile=raw", "--plan", "-"]
    if source.params.get("x_handle"):
        cmd += ["--x-handle", source.params["x_handle"]]
    try:
        proc = subprocess.run(cmd, input=plan, capture_output=True, text=True, encoding="utf-8",
                              timeout=source.params.get("timeout", 1200), env=None)
    except subprocess.TimeoutExpired:
        return FetchResult(source.id, "failed", message="last30days timed out")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        return FetchResult(source.id, "failed", message=redact(f"last30days exit {proc.returncode}: " + " | ".join(tail)))
    try:
        start = proc.stdout.index("{")
        data = json.loads(proc.stdout[start:])
    except (ValueError, json.JSONDecodeError):
        return FetchResult(source.id, "failed", message="last30days returned no JSON")
    official = source.params.get("official", [source.account])
    items = [i for i in parse_report(data, source.id, official) if in_window(i.published_at, since, until)]
    rep = _report(data)
    status_bits = []
    for name, st in (rep.get("source_status") or {}).items():
        if name in PLATFORMS:
            status_bits.append(f"{name}: {st.get('state')} ({st.get('items_returned', 0)})")
    errors = rep.get("errors_by_source") or {}
    window = f"engine window {rep.get('range_from')}..{rep.get('range_to')}"
    msg = f"{len(items)} posts in window; {window}; " + ", ".join(status_bits)
    if errors:
        msg += "; errors: " + "; ".join(f"{k}: {v}" for k, v in errors.items())
    # Only a failure on a platform we collect from (X, YouTube, ...) makes the result incomplete;
    # Reddit or web-search errors inside the engine are reported but don't affect our posts.
    our_errors = {k: v for k, v in errors.items() if k in PLATFORMS}
    rf = _date(rep.get("range_from"))
    status = "partial" if (our_errors or (rf and rf > since)) else "ok"
    return FetchResult(source.id, status, items, message=redact(msg))
