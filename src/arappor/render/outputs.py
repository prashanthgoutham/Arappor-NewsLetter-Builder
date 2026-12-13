"""Month-level companion files (sources CSV, research notes) and the per-edition PDF / DOCX / EML."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .. import issue as issue_mod
from ..period import _bounds, month_numbers, period_items

CSV_COLS = ["ref", "kind", "title", "publication_or_platform", "url", "published_at", "retrieved_at", "via", "cited_in"]


def _citations(conn, month) -> dict[str, list[str]]:
    """ref -> where it is cited (story ids, timeline, social) across both editions and the stories file."""
    cited: dict[str, set[str]] = {}

    def add(ref, where):
        cited.setdefault(ref, set()).add(where)

    for lang in issue_mod.LANGS:
        doc = issue_mod.load_issue(conn, month, lang)
        if not doc:
            continue
        for sec in doc.get("sections", []):
            for st in sec.get("stories", []):
                for ref in st.get("refs", []):
                    add(ref, f"story {st['story_id']}")
                for t in st.get("timeline", []):
                    for ref in t.get("refs", []):
                        add(ref, f"story {st['story_id']} timeline")
        for s in doc.get("social", []):
            add(s["ref"], "social")
        if (doc.get("cover") or {}).get("image_ref"):
            add(doc["cover"]["image_ref"], "cover image")
    return {k: sorted(v) for k, v in cited.items()}


def _cell(value) -> str:
    """Keep spreadsheet apps from running a cell as a formula (CSV injection): prefix risky text with '."""
    v = "" if value is None else str(value)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def write_sources_csv(conn, month: str, path: Path) -> Path:
    cited = _citations(conn, month)
    retrieved = {}
    s, e = _bounds(month)
    for r in conn.execute("select id, retrieved_at from articles where published_at>=? and published_at<?", (s, e)):
        retrieved[f"a{r[0]}"] = r[1]
    for r in conn.execute("select id, retrieved_at from social_posts where published_at>=? and published_at<?", (s, e)):
        retrieved[f"s{r[0]}"] = r[1]
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel shows Tamil correctly
        w = csv.DictWriter(f, fieldnames=CSV_COLS)
        w.writeheader()
        for it in period_items(conn, month):
            w.writerow({k: _cell(v) for k, v in {
                "ref": it["ref"], "kind": it["kind"], "title": it["title"],
                "publication_or_platform": it.get("publication") or it.get("platform") or "",
                "url": it["url"], "published_at": it["published_at"], "retrieved_at": retrieved.get(it["ref"]) or "",
                "via": it.get("via") or "", "cited_in": "; ".join(cited.get(it["ref"], [])),
            }.items()})
    return path


def write_research_md(conn, cfg, month: str, path: Path) -> Path:
    s, e = _bounds(month)
    lines = [f"# Research notes: {month}", "",
             "What was collected, what could not be reached, and how the stories were put together. "
             "For the editor; not part of the newsletter.", "", "## Sources scanned", "",
             "| Source | Kind | Last status | Items found in runs | Last message |", "|---|---|---|---|---|"]
    runs = conn.execute(
        "select so.id, so.kind, r.status, r.message, (select coalesce(sum(found),0) from scan_runs x where x.source_id=so.id "
        "and x.started_at>=? ) as found from sources so left join scan_runs r on r.id = "
        "(select max(id) from scan_runs y where y.source_id=so.id) order by so.id", (s,)).fetchall()
    gaps = []
    for r in runs:
        msg = (r["message"] or "").replace("|", "/").replace("\n", " ")[:160]
        lines.append(f"| {r['id']} | {r['kind'] or ''} | {r['status'] or 'never run'} | {r['found']} | {msg} |")
        if r["status"] in ("failed", "unavailable", "partial", None):
            gaps.append(f"- **{r['id']}**: {r['status'] or 'never run'}. {msg}")
    lines += ["", "## Coverage gaps", ""] + (gaps or ["- None recorded."])
    lines += ["", "## Month in numbers", ""] + [f"- {k}: {v}" for k, v in month_numbers(conn, month).items()]
    lines += ["", "## Stories", ""]
    for st in conn.execute("select * from stories where month=? order by id", (month,)):
        lines.append(f"### {st['id']}. {st['title']} ({st['status']})")
        if st["summary"]:
            lines.append(st["summary"])
        for t in conn.execute("select * from timeline where month=? and story_id=? order by date", (month, st["id"])):
            lines.append(f"- {t['date']} [{t['stage']}] {t['text']} ({t['ref'] or 'no source'})")
        lines.append("")
    notes = cfg.root / "issues" / month / "work" / "notes.md"
    if notes.exists():
        lines += ["## Editorial notes", "", notes.read_text(encoding="utf-8").strip(), ""]
    path = Path(path)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_all(conn, cfg, month, lang, res, out: Path, base: Path, formats) -> dict[str, Path]:
    """Write PDF/DOCX/EML for one edition and refresh the month-level CSV and research notes."""
    from . import bundle, docs, eml
    from .email import RenderError
    written: dict[str, Path] = {}
    images_dir = base / "newsletter-images"
    if "pdf" in formats:
        try:
            written["pdf"] = docs.render_pdf(out / "newsletter.html", out / "newsletter.pdf")
        except RenderError as e:
            res.warnings.append(str(e))
    if "docx" in formats:
        doc = issue_mod.load_issue(conn, month, lang)
        written["docx"] = docs.render_docx(conn, cfg, doc, images_dir, out / "newsletter.docx", res.images, draft=not res.final)
    if "eml" in formats:
        written["eml"] = eml.render_eml(res.html, res.images, images_dir, out / "newsletter.eml", res.subject)
    if "csv" in formats:
        written["csv"] = write_sources_csv(conn, month, base / "newsletter-sources.csv")
    if "research" in formats:
        written["research"] = write_research_md(conn, cfg, month, base / "newsletter-research.md")
    return written
