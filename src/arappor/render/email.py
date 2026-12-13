"""Render the email-ready newsletter (and its browser preview) from an approved issue."""
from __future__ import annotations

import html as htmllib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from .. import issue as issue_mod
from ..db import resolve_ref
from ..period import articles_by_ref, month_numbers, period_items
from ..normalize import parse_date
from . import images

SIZE_LIMIT = 100_000  # Gmail clips messages above ~102 KB
TEMPLATES = Path(__file__).resolve().parents[3] / "templates"

FONTS = {
    "en": {"serif": "Georgia,'Times New Roman',serif", "sans": "'Segoe UI',Arial,Helvetica,sans-serif", "lh": "1.6"},
    "ta": {"serif": "Georgia,'Noto Serif Tamil','Nirmala UI',Latha,serif",
           "sans": "'Noto Sans Tamil','Nirmala UI',Latha,'Segoe UI',Arial,sans-serif", "lh": "1.75"},
}
COLORS = {"red": "#A50A05", "deep": "#5C0603", "page": "#EEF0F2", "ink": "#20262E", "muted": "#5B6570",
          "rule": "#D9DDE1", "tint": "#FBF1F0", "watch": "#A86A12", "watch_tint": "#FBF5EA", "foot": "#F6F7F8"}
PLATFORMS = {"x": "X", "youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}


UNSAFE_HREF = re.compile(r'''href\s*=\s*["\']\s*((?:javascript|vbscript|data):[^"\']{0,40})''', re.I)


class RenderError(Exception):
    pass


@dataclass
class RenderResult:
    html: str
    size_bytes: int
    compact_html: str | None = None
    warnings: list[str] = field(default_factory=list)
    images: dict = field(default_factory=dict)
    subject: str = ""
    lang: str = "en"
    final: bool = False


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html", "j2"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["paras"] = lambda text: [p.strip() for p in (text or "").split("\n\n") if p.strip()]
    return env


def _fmt_date(value, strings, short=True) -> str:
    d = value if isinstance(value, date) else None
    if d is None:
        dt = parse_date(value) if value else None
        if dt is None:
            try:
                d = date.fromisoformat(str(value)[:10])
            except ValueError:
                return ""
        else:
            d = dt.date()
    name = strings["months"][d.month - 1]
    if short and strings is not None and name.isascii():
        name = name[:3]
    return f"{d.day} {name}"


def _source(conn, ref, strings) -> dict | None:
    rec = resolve_ref(conn, ref)
    if rec is None:
        return None
    url = rec["url"] or ""
    if rec["kind"] == "social":
        label = f"{PLATFORMS.get(rec['platform'], rec['platform'])} @{rec['account']}" if rec.get("account") else PLATFORMS.get(rec["platform"], rec["platform"])
    elif not url.startswith("http"):
        label = f"Arappor record: {url.split(':', 1)[-1]}"  # a document without a web link: cite, don't link
    else:
        label = rec.get("publication") or url.split("/")[2]
    return {"ref": ref, "label": label, "url": url, "link": url.startswith("http"),
            "date": _fmt_date(rec.get("published_at"), strings)}


def _cited(doc) -> set[str]:
    refs: set[str] = set()
    for sec in doc.get("sections", []):
        for st in sec.get("stories", []):
            refs.update(st.get("refs", []))
            for t in st.get("timeline", []):
                refs.update(t.get("refs", []))
    refs.update(s["ref"] for s in doc.get("social", []))
    return refs


def _directory(conn, month, doc, strings) -> list[dict]:
    cited = _cited(doc)
    chosen = (issue_mod.load_selection(conn, month) or {}).get("directory_refs")
    groups: dict[str, list[dict]] = {}
    items = period_items(conn, month)
    if chosen is not None:
        have = {it["ref"] for it in items}
        items += articles_by_ref(conn, [r for r in chosen if r not in have])
    for it in items:
        if it["ref"] in cited or (chosen is not None and it["ref"] not in chosen):
            continue
        if it["kind"] == "social":
            key = f"Arappor on {PLATFORMS.get(it['platform'], it['platform'])}" if it.get("arappor") else PLATFORMS.get(it["platform"], it["platform"])
            title = it["title"]
        else:
            key, title = it.get("publication") or it["url"].split("/")[2], it["title"]
        if not (it["url"] or "").startswith("http"):
            title = f"{title} (Arappor record: {it['url'].split(':', 1)[-1]})"
        groups.setdefault(key, []).append({"title": title, "url": it["url"], "link": (it["url"] or "").startswith("http"),
                                           "date": _fmt_date(it["published_at"], strings), "sort": it["published_at"] or ""})
    out = [{"name": k, "entries": sorted(v, key=lambda i: i["sort"])} for k, v in groups.items()]
    out.sort(key=lambda g: (not g["name"].startswith("Arappor"), -len(g["entries"]), g["name"]))
    return out


def issue_url(nl: dict, lang: str) -> str:
    """Web address of this language's full issue: <issue_base_url>/<lang>/newsletter.html (as laid out in the bundle)."""
    base = (nl.get("issue_base_url") or "").strip()
    return f"{base.rstrip('/')}/{lang}/newsletter.html" if base else ""


def build_context(conn, cfg, month: str, lang: str, final: bool, outdir: Path, compact=False) -> tuple[dict, list[str]]:
    doc = issue_mod.load_issue(conn, month, lang)
    if doc is None:
        raise RenderError(f"no {lang} copy saved for {month} (arappor issue save {month} {lang})")
    nl = cfg.newsletter
    strings = nl["strings"][lang]
    imgs, warnings = images.prepare_images(conn, cfg, doc, outdir, final)
    y, m = map(int, month.split("-"))
    month_name = strings["months"][m - 1]

    def story_ctx(st):
        sources = [s for s in (_source(conn, r, strings) for r in st.get("refs", [])) if s]
        timeline = []
        for t in st.get("timeline", []):
            timeline.append({"date": _fmt_date(t.get("date"), strings), "text": t.get("text", ""),
                             "sources": [s for s in (_source(conn, r, strings) for r in t.get("refs", [])) if s]})
        return {**st, "sources": sources, "timeline": timeline, "image": imgs.get(st.get("image_ref") or "")}

    by_key = {s["key"]: s for s in doc.get("sections", []) if s.get("stories")}
    blocks = []
    for key in nl.get("sections", []):
        if key == "social":
            items = []
            for s in doc.get("social", []):
                rec = resolve_ref(conn, s["ref"])
                if rec is None:
                    continue
                items.append({"url": rec["url"], "platform": PLATFORMS.get(rec["platform"], rec["platform"]),
                              "account": rec.get("account", ""), "date": _fmt_date(rec.get("published_at"), strings),
                              "context": s.get("context", ""), "image": imgs.get(s["ref"]),
                              "text": (rec.get("text") or "").split("\n")[0][:180]})
            if items:
                blocks.append({"key": "social", "title": strings["section_titles"]["social"], "social": items})
        elif key in by_key:
            blocks.append({"key": key, "title": strings["section_titles"][key],
                           "stories": [story_ctx(st) for st in by_key[key]["stories"]]})
    donation_after = max(0, math.ceil(len(blocks) / 2) - 1) if blocks else -1
    cover = dict(doc["cover"])
    cover["image"] = imgs.get(cover.get("image_ref") or "")
    cover["sources"] = [x for x in (_source(conn, r, strings) for r in cover.get("refs", [])) if x]
    nums = month_numbers(conn, month)
    titles = [nl["title_en"], nl["title_ta"]] if lang == "en" else [nl["title_ta"], nl["title_en"]]
    ctx = {
        "lang": lang, "f": FONTS[lang], "c": COLORS, "s": strings, "nl": nl, "titles": titles,
        "month_label": f"{month_name} {y}",
        "subject": ("" if final else "[DRAFT] ") + strings["subject"].format(month_name=month_name, year=y),
        "logo": imgs["logo"], "cover": cover, "editor_note": doc.get("editor_note", ""),
        "numbers": [{"value": nums[k], "label": strings["numbers"][k]} for k in strings["numbers"]],
        "blocks": blocks, "donation_after": donation_after, "donation": nl["donation"][lang],
        "directory": [] if compact else _directory(conn, month, doc, strings),
        "compact": compact, "issue_url": issue_url(nl, lang), "final": final, "images": imgs,
    }
    if not nl.get("image_base_url"):
        warnings.append("image_base_url is empty in config/newsletter.yaml: images only show in this local draft. "
                        "Upload newsletter-images/ to arappor.org and set the link before the final render.")
    if not nl.get("contact_email"):
        warnings.append("contact_email is empty in config/newsletter.yaml: the footer has no reply address.")
    return ctx, warnings


def render_email(conn, cfg, month: str, lang: str, final: bool, outdir: Path) -> RenderResult:
    outdir = Path(outdir)
    if final:
        if not cfg.newsletter.get("image_base_url"):
            raise RenderError("final render needs image_base_url in config/newsletter.yaml "
                              "(the arappor.org folder where newsletter-images/ is uploaded)")
        st = issue_mod.status(conn, month)[lang]
        if st["status"] not in ("copy_approved", "rendered"):
            raise RenderError(f"the {lang} copy has not been approved yet (gate 2: arappor approve {month} --stage copy --lang {lang})")
    env = _env()
    tpl = env.get_template("email.html.j2")
    ctx, warnings = build_context(conn, cfg, month, lang, final, outdir)
    html = tpl.render(**ctx)
    unsafe = UNSAFE_HREF.search(html)
    if unsafe:
        raise RenderError(f"refusing to render a link that runs code or embeds data ({unsafe.group(1)}…); "
                          "fix or remove that source in the database")
    size = len(html.encode("utf-8"))
    compact = None
    if size > SIZE_LIMIT:
        cctx = dict(ctx, compact=True, directory=[])
        compact = tpl.render(**cctx)
        if not ctx["issue_url"] and final:
            raise RenderError(f"the {lang} edition is {size // 1024} KB, so Gmail needs the compact version, whose "
                              "'Read the full story' links need issue_base_url in config/newsletter.yaml "
                              "(the arappor.org folder where the bundle's en/ and ta/ folders are uploaded)")
        if not ctx["issue_url"]:
            warnings.append("issue_base_url is empty: the compact email cannot link to the full online issue yet.")
        warnings.append(f"{lang} edition is {size // 1024} KB; Gmail clips above ~100 KB, so a compact version was also produced "
                        f"({len(compact.encode('utf-8')) // 1024} KB).")
    return RenderResult(html=html, size_bytes=size, compact_html=compact, warnings=warnings, images=ctx["images"],
                        subject=ctx["subject"], lang=lang, final=final)


def render_preview(result: RenderResult, month: str, lang: str, links: dict[str, str]) -> str:
    env = _env()
    return env.get_template("preview.html.j2").render(
        srcdoc=Markup(htmllib.escape(result.html, quote=True)),
        compact_srcdoc=Markup(htmllib.escape(result.compact_html, quote=True)) if result.compact_html else None,
        month=month, lang=lang, links=links,
        size_kb=result.size_bytes // 1024, warnings=result.warnings, subject=result.subject,
        has_compact=result.compact_html is not None)
