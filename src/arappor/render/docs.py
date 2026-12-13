"""PDF (via headless Microsoft Edge) and DOCX (python-docx, built from the issue JSON) editions."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt, RGBColor, Cm

from ..db import resolve_ref
from ..period import month_numbers
from .email import PLATFORMS, RenderError, _fmt_date

EDGE_PATHS = [Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
              Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")]
RED, DEEP, INK, MUTED = RGBColor(0xA5, 0x0A, 0x05), RGBColor(0x5C, 0x06, 0x03), RGBColor(0x20, 0x26, 0x2E), RGBColor(0x5B, 0x65, 0x70)


# ---------------------------------------------------------------- PDF

def _edge() -> str:
    for p in EDGE_PATHS:
        if Path(p).exists():
            return str(p)
    found = shutil.which("msedge")
    if found:
        return found
    raise RenderError("PDF needs Microsoft Edge (msedge.exe), which was not found. Install Edge, or print "
                      "newsletter.html to PDF from any browser.")


def render_pdf(html_path: Path, pdf_path: Path) -> Path:
    edge = _edge()
    html_path, pdf_path = Path(html_path).resolve(), Path(pdf_path).resolve()
    cmd = [edge, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--run-all-compositor-stages-before-draw",
           "--virtual-time-budget=10000", f"--print-to-pdf={pdf_path}", html_path.as_uri()]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise RenderError(f"Edge did not produce a PDF (exit {r.returncode}): {r.stderr.strip()[-300:]}")
    return pdf_path


# ---------------------------------------------------------------- DOCX

# Child order of <w:rPr> required by the WordprocessingML schema (strict readers reject other orders).
_RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline",
              "shadow", "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w",
              "kern", "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign",
              "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath"]


def _order_rpr(rpr) -> None:
    kids = list(rpr)
    rank = {n: i for i, n in enumerate(_RPR_ORDER)}
    kids.sort(key=lambda el: rank.get(el.tag.split("}")[-1], len(rank)))
    for el in kids:
        rpr.remove(el)
        rpr.append(el)

def _font(run, lang, size=None, bold=None, color=None, serif=False):
    run.font.name = ("Georgia" if serif else "Segoe UI")
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:cs", "w:eastAsia"):
        fonts.set(qn(attr), "Nirmala UI")
    if lang == "ta":
        for attr in ("w:ascii", "w:hAnsi"):
            fonts.set(qn(attr), "Nirmala UI")
        lang_el = rpr.find(qn("w:lang"))
        if lang_el is None:
            lang_el = OxmlElement("w:lang")
            rpr.append(lang_el)
        lang_el.set(qn("w:bidi"), "ta-IN")
    if size:
        run.font.size = Pt(size)
        szcs = rpr.find(qn("w:szCs"))
        if szcs is None:
            szcs = OxmlElement("w:szCs")
            rpr.append(szcs)
        szcs.set(qn("w:val"), str(int(size * 2)))
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    _order_rpr(rpr)
    return run


def _hyperlink(paragraph, url, text, lang, color=RED, size=10):
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = paragraph.add_run(text)
    _font(run, lang, size=size, color=color)
    run.font.underline = True
    link.append(run._element)
    paragraph._p.append(link)


def _para(doc, text, lang, size=11, bold=False, color=INK, serif=False, space_after=6, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    if align is not None:
        p.alignment = align
    if text:
        _font(p.add_run(text), lang, size=size, bold=bold, color=color, serif=serif)
    return p


def _shade(cell, hex_fill):
    tcpr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcpr.append(shd)


def _source_label(rec):
    if rec["kind"] != "social" and not (rec["url"] or "").startswith("http"):
        return f"Arappor record: {rec['url'].split(':', 1)[-1]}"
    if rec["kind"] == "social":
        name = PLATFORMS.get(rec["platform"], rec["platform"])
        return f"{name} @{rec['account']}" if rec.get("account") else name
    return rec.get("publication") or rec["url"].split("/")[2]


def _sources(doc, conn, refs, lang, label):
    recs = [r for r in (resolve_ref(conn, ref) for ref in refs) if r]
    if not recs:
        return
    p = _para(doc, f"{label}: ", lang, size=9, color=MUTED, space_after=10)
    for i, rec in enumerate(recs):
        if (rec["url"] or "").startswith("http"):
            _hyperlink(p, rec["url"], _source_label(rec), lang, size=9)
        else:  # a document without a web link: cite it, don't link it
            _font(p.add_run(_source_label(rec)), lang, size=9, color=MUTED)
        if i < len(recs) - 1:
            _font(p.add_run("; "), lang, size=9, color=MUTED)


def _picture(doc, image_dir, info, width_cm):
    if info and (Path(image_dir) / info.file).exists():
        doc.add_picture(str(Path(image_dir) / info.file), width=Cm(width_cm))
        return True
    return False


def render_docx(conn, cfg, issue: dict, image_dir: Path, path: Path, image_infos: dict | None = None,
                draft: bool = False) -> Path:
    from . import images as images_mod
    nl, lang, month = cfg.newsletter, issue["language"], issue["month"]
    s = nl["strings"][lang]
    y, m = map(int, month.split("-"))
    image_dir = Path(image_dir)
    infos = image_infos or {}
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2)

    if draft:
        _para(doc, "DRAFT – not approved for sending", lang, size=10, bold=True, color=RGBColor(0x6B, 0x4A, 0x00))
    # masthead: logo + both titles
    head = doc.add_table(rows=1, cols=2)
    head.autofit = False
    logo = image_dir / "logo@2x.png"
    if not logo.exists():
        images_mod.make_logo(cfg, image_dir)
    head.cell(0, 0).width, head.cell(0, 1).width = Cm(2.6), Cm(14)
    head.cell(0, 0).paragraphs[0].add_run().add_picture(str(logo), width=Cm(2.2))
    titles = [nl["title_en"], nl["title_ta"]] if lang == "en" else [nl["title_ta"], nl["title_en"]]
    c = head.cell(0, 1)
    _font(c.paragraphs[0].add_run(titles[0]), lang, size=20, bold=True, color=INK, serif=True)
    _font(c.add_paragraph().add_run(titles[1]), lang, size=12, color=RED)
    _font(c.add_paragraph().add_run(f"{s['months'][m - 1]} {y}  |  {s['issue_label']}"), lang, size=9, color=MUTED)

    # cover
    cover = issue["cover"]
    _para(doc, "", lang, space_after=4)
    _para(doc, cover.get("kicker") or s["section_titles"]["cover"], lang, size=10, bold=True, color=RED, space_after=2)
    _para(doc, cover["headline"], lang, size=24, bold=True, serif=True, space_after=4)
    if cover.get("dek"):
        _para(doc, cover["dek"], lang, size=13, color=MUTED, space_after=8)
    _picture(doc, image_dir, infos.get(cover.get("image_ref") or ""), 16.5)
    for para in [p for p in cover.get("intro", "").split("\n\n") if p.strip()]:
        _para(doc, para.strip(), lang, size=11.5)
    _sources(doc, conn, cover.get("refs", []), lang, s["sources"])
    if issue.get("editor_note"):
        _para(doc, s["editor_note"], lang, size=9, bold=True, color=MUTED, space_after=0)
        _para(doc, issue["editor_note"], lang, size=10, color=MUTED)

    # numbers
    nums = month_numbers(conn, month)
    _para(doc, s["section_titles"]["numbers"], lang, size=16, bold=True, serif=True, space_after=4)
    t = doc.add_table(rows=0, cols=2)
    for key, label in s["numbers"].items():
        row = t.add_row().cells
        _font(row[0].paragraphs[0].add_run(label), lang, size=10.5)
        rp = row[1].paragraphs[0]
        rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _font(rp.add_run(str(nums[key])), lang, size=14, bold=True, color=RED, serif=True)

    # sections, donation at the middle (same rule as the email)
    by_key = {sec["key"]: sec for sec in issue.get("sections", []) if sec.get("stories")}
    blocks = [k for k in nl["sections"] if (k == "social" and issue.get("social")) or k in by_key]
    donation_after = max(0, -(-len(blocks) // 2) - 1) if blocks else -1

    def donation():
        d = nl["donation"][lang]
        box = doc.add_table(rows=1, cols=1)
        cell = box.cell(0, 0)
        _shade(cell, "5C0603")
        _font(cell.paragraphs[0].add_run(d["heading"]), lang, size=16, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF), serif=True)
        _font(cell.add_paragraph().add_run(d["body"]), lang, size=11, color=RGBColor(0xF3, 0xE3, 0xE2))
        bp = cell.add_paragraph()
        _hyperlink(bp, nl["donate_url"], d["button"], lang, color=RGBColor(0xFF, 0xFF, 0xFF), size=12)
        _font(cell.add_paragraph().add_run(d["note"]), lang, size=9.5, color=RGBColor(0xE7, 0xC9, 0xC7))
        _para(doc, "", lang, space_after=4)

    if donation_after < 0:
        donation()
    for i, key in enumerate(blocks):
        _para(doc, "", lang, space_after=2)
        _para(doc, s["section_titles"][key], lang, size=16, bold=True, serif=True, color=RED if key != "watch" else INK, space_after=6)
        if key == "social":
            for item in issue["social"]:
                rec = resolve_ref(conn, item["ref"])
                if not rec:
                    continue
                p = _para(doc, f"{_source_label(rec)}: {item.get('context') or (rec.get('text') or '')[:180]}  ", lang, size=10.5)
                _hyperlink(p, rec["url"], s["view_post"], lang, size=10)
        else:
            for st in by_key[key]["stories"]:
                if st.get("kicker"):
                    _para(doc, st["kicker"], lang, size=9.5, bold=True, color=RED, space_after=1)
                _para(doc, st["headline"], lang, size=14, bold=True, serif=True, space_after=4)
                if key == "watch":
                    _para(doc, st.get("latest") or st.get("summary", ""), lang)
                else:
                    _picture(doc, image_dir, infos.get(st.get("image_ref") or ""), 15)
                    for para in st.get("body", []):
                        _para(doc, para, lang)
                    if st.get("arappor_highlighted"):
                        box = doc.add_table(rows=1, cols=1)
                        cell = box.cell(0, 0)
                        _shade(cell, "FBF1F0")
                        _font(cell.paragraphs[0].add_run(s["arappor_highlighted"]), lang, size=9.5, bold=True, color=RED)
                        _font(cell.add_paragraph().add_run(st["arappor_highlighted"]), lang, size=10.5)
                        _para(doc, "", lang, space_after=2)
                    for label_key, field in (("media_reported", "media_reported"),):
                        if st.get(field):
                            _para(doc, s[label_key], lang, size=9.5, bold=True, space_after=1)
                            _para(doc, st[field], lang, size=10.5)
                    if st.get("timeline"):
                        _para(doc, s["timeline"], lang, size=9.5, bold=True, space_after=1)
                        for tl in st["timeline"]:
                            _para(doc, f"{_fmt_date(tl['date'], s) or tl['date']}  {tl['text']}", lang, size=10, space_after=2)
                    if st.get("latest"):
                        _para(doc, s["latest"], lang, size=9.5, bold=True, space_after=1)
                        _para(doc, st["latest"], lang, size=10.5)
                _sources(doc, conn, st.get("refs", []), lang, s["sources"])
        if i == donation_after:
            _para(doc, "", lang, space_after=2)
            donation()

    # footer
    _para(doc, "", lang)
    p = _para(doc, f"{s['follow']}: ", lang, size=9.5, color=MUTED)
    for name, url in nl["social_links"].items():
        _hyperlink(p, url, {"x": "X"}.get(name, name.capitalize()), lang, size=9.5)
        _font(p.add_run("  "), lang, size=9.5)
    _hyperlink(p, nl["website"], "arappor.org", lang, size=9.5)
    path = Path(path)
    doc.save(path)
    return path
