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


def _load_json(path):
    import json
    from pathlib import Path
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cmd_select(a):
    from . import issue
    cfg, conn = _ctx()
    path = a.path or (work_dir(cfg, a.month) / "selection.json")
    try:
        issue.save_selection(conn, a.month, _load_json(path))
    except issue.IssueError as e:
        _out("Selection NOT saved:\n  - " + str(e).replace("; ", "\n  - "))
        return 1
    rows = [dict(r) for r in conn.execute(
        "select s.section, s.position, s.story_id, st.title, st.status from selections s join stories st "
        "on st.month=s.month and st.id=s.story_id where s.month=? order by s.section, s.position", (a.month,))]
    _out(table(rows, ["section", "position", "story_id", "status", "title"], {"title": 80}))
    _out("\nSelection saved. Waiting for approval (gate 1): arappor approve %s --stage selection --by <name>" % a.month)
    return 0


def cmd_issue(a):
    from . import issue
    cfg, conn = _ctx()
    path = a.path or (work_dir(cfg, a.month) / f"issue.{a.lang}.json")
    try:
        issue.save_issue(conn, a.month, a.lang, _load_json(path))
    except issue.IssueError as e:
        _out(f"{a.lang} copy NOT saved:\n  - " + str(e).replace("; ", "\n  - "))
        return 1
    _out(f"{a.lang} copy saved. Render a draft with: arappor render {a.month} --lang {a.lang}")
    return 0


def cmd_approve(a):
    from . import issue
    _, conn = _ctx()
    try:
        issue.approve(conn, a.month, a.stage, a.lang, a.by)
    except issue.IssueError as e:
        _out(f"Not approved: {e}")
        return 1
    _out(f"Approved {a.stage}{' (' + a.lang + ')' if a.lang else ''} for {a.month} by {a.by}.")
    return cmd_status(a)


def cmd_status(a):
    from . import issue, period
    _, conn = _ctx()
    st = issue.status(conn, a.month)
    _out(table([{"language": k, **v} for k, v in st.items()],
               ["language", "status", "has_copy", "selection_approved_at", "copy_approved_at", "approved_by"]))
    _out("\nMonth in numbers: " + ", ".join(f"{k}={v}" for k, v in period.month_numbers(conn, a.month).items()))
    return 0


@extra
def _register_issue(sub):
    s = sub.add_parser("select", help="save selection.json (story picks) written by Claude")
    s.add_argument("action", choices=["save"])
    s.add_argument("month")
    s.add_argument("path", nargs="?")
    s.set_defaults(fn=cmd_select)
    s = sub.add_parser("issue", help="save issue.<lang>.json (the written copy)")
    s.add_argument("action", choices=["save"])
    s.add_argument("month")
    s.add_argument("lang", choices=["en", "ta"])
    s.add_argument("path", nargs="?")
    s.set_defaults(fn=cmd_issue)
    s = sub.add_parser("approve", help="record a human approval (gate 1: selection, gate 2: copy per language)")
    s.add_argument("month")
    s.add_argument("--stage", choices=["selection", "copy"], required=True)
    s.add_argument("--lang", choices=["en", "ta"])
    s.add_argument("--by", required=True, help="name of the person approving")
    s.set_defaults(fn=cmd_approve)
    s = sub.add_parser("status", help="approval state and month-in-numbers")
    s.add_argument("month")
    s.set_defaults(fn=cmd_status)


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
