"""`arappor` command line."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import db
from .config import load_config
from .normalize import IST, parse_date

ROOT = Path(__file__).resolve().parents[2]


def _out(text: str = "") -> None:
    print(text)


def table(rows: list[dict], cols: list[str], widths: dict[str, int] | None = None) -> str:
    widths = widths or {}
    if not rows:
        return "(none)"
    w = {c: min(widths.get(c, 60), max(len(c), *(len(str(r.get(c) if r.get(c) is not None else "")) for r in rows))) for c in cols}
    line = "  ".join(c.ljust(w[c]) for c in cols)
    out = [line, "  ".join("-" * w[c] for c in cols)]
    for r in rows:
        out.append("  ".join(str(r.get(c) if r.get(c) is not None else "")[: w[c]].ljust(w[c]) for c in cols))
    return "\n".join(out)


def _ctx():
    cfg = load_config(ROOT)
    conn = db.connect(cfg.db_path)
    return cfg, conn


def _date_arg(s: str | None):
    if not s:
        return None
    d = parse_date(s)
    if d is None:
        raise SystemExit(f"Not a date: {s}")
    return d


def period_bounds(month: str):
    from .period import period_bounds as pb
    return pb(month)


# ------------------------------------------------------------------ commands

def cmd_scan(a):
    from . import scan
    cfg, conn = _ctx()
    if getattr(a, "scheduled", False):
        from .scheduler import scheduled_gate
        go, note = scheduled_gate(cfg, conn)
        _out(note)
        if not go:
            return 0
    ids = a.sources.split(",") if a.sources else (None if cfg.schedule.sources == "all" else list(cfg.schedule.sources))
    outcomes = scan.run_scan(cfg, conn, scan.make_client(), ids, _date_arg(a.since), _date_arg(a.until),
                             resolve_budget=a.resolve_budget, progress=lambda m: print("  " + m, flush=True))
    n = scan.enrich(conn, cfg, scan.make_client(), limit=a.enrich)
    _out(table([o.__dict__ for o in outcomes], ["source_id", "status", "found", "new", "message"], {"message": 90}))
    _out(f"\nPage metadata added for {n} articles.")
    return 0


def cmd_backfill(a):
    from . import scan
    cfg, conn = _ctx()
    since, until = period_bounds(a.month)
    mechs = {"gnews", "gdelt", "notes", "youtube_rss", "rss"}
    ids = [s.id for s in cfg.sources if s.mechanism in mechs and s.enabled]
    if a.sources:
        ids = a.sources.split(",")
    outcomes = scan.run_scan(cfg, conn, scan.make_client(), ids, since, until, resolve_budget=a.resolve_budget,
                             progress=lambda m: print("  " + m, flush=True))
    n = scan.enrich(conn, cfg, scan.make_client(), limit=a.enrich)
    _out(table([o.__dict__ for o in outcomes], ["source_id", "status", "found", "new", "message"], {"message": 90}))
    _out(f"\nPage metadata added for {n} articles.")
    return 0


def cmd_import_last30days(a):
    from . import scan
    from .connectors import last30days as l30
    cfg, conn = _ctx()
    src = next(s for s in cfg.sources if s.mechanism == "last30days")
    data = json.loads(Path(a.path).read_text(encoding="utf-8"))
    items = l30.parse_report(data, src.id, src.params.get("official", [src.account]))
    new = scan.store_items(conn, cfg, src, items)
    _out(f"Imported {len(items)} posts from {a.path} ({new} new).")
    return 0


def cmd_health(a):
    from . import scan
    _, conn = _ctx()
    _out(table(scan.health(conn), ["id", "status", "last_success_at", "last_found", "last_new", "last_error"],
               {"last_error": 80, "last_success_at": 25}))
    return 0


def cmd_verify_feeds(a):
    from . import scan
    cfg, _ = _ctx()
    _out(table(scan.verify_feeds(cfg, scan.make_client()), ["id", "status", "items", "url"], {"url": 90}))
    return 0


def cmd_items(a):
    _, conn = _ctx()
    since, until = period_bounds(a.month)
    q = ["select id, published_at, publication, title, topics, locations, canonical_url from articles "
         "where relevant=1 and published_at>=? and published_at<?"]
    args: list = [since.isoformat(), until.isoformat()]
    for col, val in (("publication", a.publisher), ("topics", a.topic), ("locations", a.location)):
        if val:
            q.append(f"and {col} like ?")
            args.append(f"%{val}%")
    if a.q:
        q.append("and (title like ? or description like ?)")
        args += [f"%{a.q}%", f"%{a.q}%"]
    q.append("order by published_at")
    rows = [dict(r, ref=f"a{r['id']}", published_at=(r["published_at"] or "")[:10]) for r in conn.execute(" ".join(q), args)]
    _out(table(rows, ["ref", "published_at", "publication", "title", "topics"], {"title": 80, "topics": 40}))
    social = [dict(r, ref=f"s{r['id']}", published_at=(r["published_at"] or "")[:10], text=(r["text"] or "").replace("\n", " "))
              for r in conn.execute("select id, platform, account, published_at, text from social_posts "
                                    "where published_at>=? and published_at<? order by published_at",
                                    (since.isoformat(), until.isoformat()))]
    if not (a.publisher or a.topic or a.location or a.q):
        _out("\nSocial posts:")
        _out(table(social, ["ref", "published_at", "platform", "account", "text"], {"text": 90}))
    _out(f"\n{len(rows)} articles, {len(social)} social posts")
    return 0


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="arappor", description="Your Arappor – Last Month: collect, organise and render.")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="collect from sources (incremental)")
    s.add_argument("--sources", help="comma-separated source ids (default: schedule.yaml sources)")
    s.add_argument("--since")
    s.add_argument("--until")
    s.add_argument("--scheduled", action="store_true", help="used by Task Scheduler: only runs on configured days")
    s.add_argument("--resolve-budget", type=int, default=300)
    s.add_argument("--enrich", type=int, default=200)
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("backfill", help="collect a past month from searchable sources")
    s.add_argument("month", help="YYYY-MM")
    s.add_argument("--sources")
    s.add_argument("--resolve-budget", type=int, default=600)
    s.add_argument("--enrich", type=int, default=300)
    s.set_defaults(fn=cmd_backfill)

    s = sub.add_parser("import-last30days", help="import a saved last30days report (JSON)")
    s.add_argument("path")
    s.set_defaults(fn=cmd_import_last30days)

    sub.add_parser("health", help="per-source status").set_defaults(fn=cmd_health)
    sub.add_parser("verify-feeds", help="check every RSS feed").set_defaults(fn=cmd_verify_feeds)

    s = sub.add_parser("items", help="browse collected items for a month")
    s.add_argument("--month", required=True)
    s.add_argument("--publisher")
    s.add_argument("--topic")
    s.add_argument("--location")
    s.add_argument("--q")
    s.set_defaults(fn=cmd_items)

    for register in _EXTRA:
        register(sub)
    return p


_EXTRA: list = []


def extra(fn):
    """Later modules add sub-commands through this hook."""
    _EXTRA.append(fn)
    return fn


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    from . import commands  # noqa: F401  (registers issue / render / schedule / skill commands)
    args = build_parser().parse_args(argv)
    return args.fn(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
