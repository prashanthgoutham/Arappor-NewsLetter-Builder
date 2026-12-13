"""Sub-commands added by later modules (stories, issues, rendering, scheduling, skill)."""
from __future__ import annotations

from .cli import _ctx, _out, extra, table


def work_dir(cfg, month: str):
    d = cfg.root / "issues" / month / "work"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- period / stories

def cmd_period(a):
    from . import cluster, period
    cfg, conn = _ctx()
    n = cluster.build_events(conn, a.month)
    out = period.export_period(conn, a.month, work_dir(cfg, a.month) / "period.json")
    import json
    data = json.loads(out.read_text(encoding="utf-8"))
    _out(f"{data['counts']['articles']} relevant articles and {data['counts']['social']} social posts in {a.month}; "
         f"{n} events ({len(data['multi_source_events'])} with several sources).")
    _out(f"Wrote {out}")
    return 0


def cmd_stories(a):
    from . import period
    cfg, conn = _ctx()
    path = a.path or (work_dir(cfg, a.month) / "stories.json")
    n = period.import_stories(conn, a.month, path)
    rows = [dict(r) for r in conn.execute("select id, status, title from stories where month=? order by id", (a.month,))]
    _out(table(rows, ["id", "status", "title"], {"title": 90}))
    _out(f"\nImported {n} stories for {a.month}.")
    return 0


@extra
def _register_period(sub):
    s = sub.add_parser("period", help="group the month's items into events and export period.json for Claude")
    s.add_argument("month")
    s.set_defaults(fn=cmd_period)
    s = sub.add_parser("stories", help="import stories.json written by Claude")
    s.add_argument("action", choices=["import"])
    s.add_argument("month")
    s.add_argument("path", nargs="?")
    s.set_defaults(fn=cmd_stories)
