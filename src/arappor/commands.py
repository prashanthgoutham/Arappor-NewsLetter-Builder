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


def issue_dir(cfg, month: str):
    d = cfg.root / "issues" / month
    d.mkdir(parents=True, exist_ok=True)
    return d


def render_language(cfg, conn, month, lang, final, formats=("pdf", "docx", "eml", "csv", "research", "bundle")):
    """Render one edition and every output beside it. Returns (folder, RenderResult, written paths)."""
    from . import issue
    from .render import email as remail
    from .render.emailsafe import check_email_html
    base = issue_dir(cfg, month)
    out = base / lang
    out.mkdir(parents=True, exist_ok=True)
    res = remail.render_email(conn, cfg, month, lang, final=final, outdir=base)
    written = {"html": out / "newsletter.html"}
    written["html"].write_text(res.html, encoding="utf-8")
    if res.compact_html:
        written["compact"] = out / "newsletter-compact.html"
        written["compact"].write_text(res.compact_html, encoding="utf-8")
    from .render import outputs
    doc_formats = [f for f in formats if f not in ("bundle",)]
    written.update(outputs.write_all(conn, cfg, month, lang, res, out, base, doc_formats))
    links = {k: (p.name if p.parent == out else f"../{p.name}") for k, p in written.items()
             if k in ("pdf", "docx", "eml", "csv")}
    if "compact" in written:
        links["compact email"] = written["compact"].name
    written["preview"] = out / "newsletter-preview.html"
    written["preview"].write_text(remail.render_preview(res, month, lang, links), encoding="utf-8")
    if final:
        issue.mark_rendered(conn, month, lang)
        if "bundle" in formats:  # only finals are bundled, and only once the preview is written
            from .render import bundle
            written["bundle"] = bundle.make_bundle(cfg, month, conn)
    res.warnings += [f"email check: {p}" for p in check_email_html(res.html, final=final)]
    return out, res, written


def cmd_render(a):
    from .render.email import RenderError
    cfg, conn = _ctx()
    code = 0
    for lang in (a.lang,) if a.lang else ("en", "ta"):
        try:
            out, res, written = render_language(cfg, conn, a.month, lang, a.final)
        except RenderError as e:
            _out(f"{lang}: not rendered. {e}")
            code = 1
            continue
        _out(f"{lang}: {'FINAL' if a.final else 'draft'} rendered, {res.size_bytes // 1024} KB. Subject: {res.subject}")
        for k, p in written.items():
            _out(f"  {k:9} {p}")
        for w in res.warnings:
            _out(f"  note: {w}")
    return code


def cmd_image(a):
    from .render import images
    _, conn = _ctx()
    iid = images.permit(conn, a.url, a.basis, a.attribution, a.alt or "", a.caption or "")
    _out(f"Recorded permission for image {iid}: {a.url}\nUse it as image_ref \"img:{iid}\" (or via the article that carries it).")
    return 0


def cmd_bundle(a):
    from .render import bundle, outputs
    cfg, conn = _ctx()
    base = issue_dir(cfg, a.month)
    outputs.write_sources_csv(conn, a.month, base / "newsletter-sources.csv")
    outputs.write_research_md(conn, cfg, a.month, base / "newsletter-research.md")
    z = bundle.make_bundle(cfg, a.month, conn)
    _out(f"Wrote {z} ({z.stat().st_size // 1024} KB)")
    return 0


@extra
def _register_render(sub):
    s = sub.add_parser("bundle", help="zip both editions, images, sources CSV and research notes")
    s.add_argument("month")
    s.set_defaults(fn=cmd_bundle)
    s = sub.add_parser("render", help="render the newsletter (draft by default; --final after gate 2 and image upload)")
    s.add_argument("month")
    s.add_argument("--lang", choices=["en", "ta"])
    s.add_argument("--final", action="store_true", help="use image_base_url links; needs the copy approved")
    s.set_defaults(fn=cmd_render)
    s = sub.add_parser("image", help="record permission to reproduce an image")
    s.add_argument("action", choices=["permit"])
    s.add_argument("url")
    s.add_argument("--basis", required=True, help="licence or written permission, e.g. 'own photo' or 'email from The Hindu, 2 Dec'")
    s.add_argument("--attribution", required=True, help="credit line shown under the image")
    s.add_argument("--alt")
    s.add_argument("--caption")
    s.set_defaults(fn=cmd_image)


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


# ---------------------------------------------------------------- schedule

def cmd_schedule(a):
    from . import scheduler
    cfg, _ = _ctx()
    if a.action == "install":
        names = scheduler.install(cfg)
        _out("Installed: " + ", ".join(names))
        _out(f"Scan days: {cfg.schedule.days} at {cfg.schedule.times} ({cfg.schedule.timezone}). "
             "Logs: data/logs/scheduled-scan.log")
    elif a.action == "remove":
        removed = scheduler.remove()
        _out("Removed: " + (", ".join(removed) if removed else "nothing was installed"))
    else:
        _out(scheduler.show())
    return 0


@extra
def _register_schedule(sub):
    s = sub.add_parser("schedule", help="install, remove or show the Windows scheduled scans")
    s.add_argument("action", choices=["install", "remove", "show"])
    s.set_defaults(fn=cmd_schedule)


# ---------------------------------------------------------------- skill

def install_skill(root, dest=None):
    import shutil
    from pathlib import Path
    src = Path(root) / "skill"
    dest = Path(dest) if dest else Path.home() / ".claude" / "skills" / "arappor-newsletter"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    return dest


def cmd_skill(a):
    from .config import load_config
    from pathlib import Path
    cfg = load_config(Path.cwd())
    dest = install_skill(cfg.root)
    _out(f"Installed the Claude skill to {dest}. In Claude Code, ask for \"last month's Arappor newsletter\" "
         "or run /arappor-newsletter.")
    return 0


@extra
def _register_skill(sub):
    s = sub.add_parser("skill", help="install the Claude skill into ~/.claude/skills/arappor-newsletter")
    s.add_argument("action", choices=["install"])
    s.set_defaults(fn=cmd_skill)


def cmd_rescore(a):
    from . import scan
    cfg, conn = _ctx()
    n = scan.rescore(conn, cfg)
    if a.resolve:
        from .connectors import gnews
        r = scan.resolve_pending(conn, gnews.resolve, a.resolve)
        _out(f"Resolved {r} Google News links.")
    total = conn.execute("select count(*) from articles where relevant=1").fetchone()[0]
    _out(f"Relevance recomputed: {n} articles changed; {total} relevant in total.")
    return 0


@extra
def _register_rescore(sub):
    s = sub.add_parser("rescore", help="recompute article relevance after changing keywords (and retry unresolved links)")
    s.add_argument("--resolve", type=int, default=0, metavar="N", help="also retry up to N unresolved Google News links")
    s.set_defaults(fn=cmd_rescore)
