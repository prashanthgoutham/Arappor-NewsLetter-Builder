import csv
import email
import shutil
import zipfile
from email import policy
from pathlib import Path

import pytest
from docx import Document

from arappor import issue
from arappor.render import bundle, docs, eml, outputs

from .test_render_email import _doc, _render, world  # noqa: F401  (fixture)

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def test_eml_has_cid_images_and_no_external_srcs(world, tmp_path):
    res = _render(world)
    path = eml.render_eml(res.html, res.images, world["out"] / "newsletter-images", tmp_path / "n.eml", res.subject)
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    assert msg["Subject"] == res.subject and msg["From"] is None and msg["To"] is None
    assert msg.get_content_type() == "multipart/related"
    html = msg.get_body(("html",)).get_content()
    assert "../newsletter-images/" not in html and 'src="cid:logo@2x.png"' in html
    cids = {p["Content-ID"].strip("<>") for p in msg.iter_attachments() if p["Content-ID"]} | \
           {p["Content-ID"].strip("<>") for p in msg.walk() if p["Content-ID"]}
    assert "logo@2x.png" in cids


def test_docx_contains_titles_and_donate_link(world, tmp_path):
    _render(world)
    doc = issue.load_issue(world["conn"], "2026-11", "en")
    path = docs.render_docx(world["conn"], world["cfg"], doc, world["out"] / "newsletter-images", tmp_path / "n.docx")
    d = Document(path)
    text = "\n".join(p.text for p in d.paragraphs) + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    assert "Your Arappor – Last Month" in text and "உங்கள் அறப்போர் – கடந்த மாதம்" in text
    assert "The cover headline" in text and "This fight runs on you" in text
    rels = [r.target_ref for r in d.part.rels.values() if "hyperlink" in r.reltype]
    assert "https://donate.arappor.org" in [r.rstrip("/") for r in rels]
    assert "https://www.thehindu.com/a1" in rels
    assert len(d.inline_shapes) >= 1  # the logo


def test_docx_tamil_runs_use_nirmala(world, tmp_path):
    issue.save_issue(world["conn"], "2026-11", "ta", _doc(world["refs"], "ta"))
    world["out"].mkdir(parents=True, exist_ok=True)
    from arappor.render import images
    images.prepare_images(world["conn"], world["cfg"], _doc(world["refs"], "ta"), world["out"], False)
    path = docs.render_docx(world["conn"], world["cfg"], issue.load_issue(world["conn"], "2026-11", "ta"),
                            world["out"] / "newsletter-images", tmp_path / "t.docx")
    xml = Document(path).element.xml
    assert "Nirmala UI" in xml


def test_sources_csv_has_every_cited_ref(world, tmp_path):
    _render(world)
    path = outputs.write_sources_csv(world["conn"], "2026-11", tmp_path / "s.csv")
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert list(rows[0].keys()) == ["ref", "kind", "title", "publication_or_platform", "url", "published_at",
                                    "retrieved_at", "via", "cited_in"]
    by_ref = {r["ref"]: r for r in rows}
    for ref in (world["refs"]["a"], world["refs"]["b"], world["refs"]["s"]):
        assert by_ref[ref]["cited_in"], ref
    assert by_ref[world["refs"]["c"]]["cited_in"] == ""  # collected but not cited


def test_research_md_lists_unavailable_sources(world, tmp_path):
    conn = world["conn"]
    conn.execute("insert into sources(id, name, kind) values('meta-facebook','Facebook page','social')")
    conn.execute("insert into scan_runs(source_id, started_at, finished_at, status, found, message) values "
                 "('meta-facebook','2026-11-30T06:30:00+05:30','2026-11-30T06:30:01+05:30','unavailable',0,'META_PAGE_TOKEN is not set')")
    conn.commit()
    _render(world)
    work = world["cfg"].root / "issues" / "2026-11" / "work"
    work.mkdir(parents=True)
    (work / "notes.md").write_text("Linked stories 1 and 3: same STP tender number.", encoding="utf-8")
    path = outputs.write_research_md(conn, world["cfg"], "2026-11", tmp_path / "r.md")
    text = path.read_text(encoding="utf-8")
    assert "meta-facebook" in text and "unavailable" in text and "META_PAGE_TOKEN is not set" in text
    assert "same STP tender number" in text
    assert "S1" in text  # story titles with timelines


def test_bundle_contains_expected_files(world):
    base = world["cfg"].root / "issues" / "2026-11"
    for lang in ("en", "ta"):
        (base / lang).mkdir(parents=True)
        (base / lang / "newsletter.html").write_text("x", encoding="utf-8")
    (base / "newsletter-images").mkdir()
    (base / "newsletter-images" / "logo@2x.png").write_bytes(b"png")
    (base / "newsletter-sources.csv").write_text("ref", encoding="utf-8")
    (base / "newsletter-research.md").write_text("# r", encoding="utf-8")
    (base / "work").mkdir()
    (base / "work" / "period.json").write_text("{}", encoding="utf-8")
    z = bundle.make_bundle(world["cfg"], "2026-11")
    names = set(zipfile.ZipFile(z).namelist())
    assert {"en/newsletter.html", "ta/newsletter.html", "newsletter-images/logo@2x.png",
            "newsletter-sources.csv", "newsletter-research.md"} <= names
    assert not any(n.startswith("work/") for n in names)


@pytest.mark.skipif(not EDGE.exists(), reason="Microsoft Edge not installed")
def test_pdf_created(world, tmp_path):
    res = _render(world, lang="ta")
    html = world["out"] / "ta" / "newsletter.html"
    html.parent.mkdir(parents=True, exist_ok=True)
    html.write_text(res.html, encoding="utf-8")
    pdf = docs.render_pdf(html, tmp_path / "n.pdf")
    assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 10_000


def test_pdf_missing_edge_is_clear(tmp_path, monkeypatch):
    monkeypatch.setattr(docs, "EDGE_PATHS", [tmp_path / "nope.exe"])
    monkeypatch.setattr(shutil, "which", lambda name: None)
    from arappor.render.email import RenderError
    with pytest.raises(RenderError, match="Edge"):
        docs.render_pdf(tmp_path / "a.html", tmp_path / "a.pdf")


def test_draft_render_does_not_bundle_and_preview_comes_first(world, monkeypatch):
    """I3: drafts are never bundled; the bundle (final only) contains the current preview."""
    from arappor import commands
    cfg, conn = world["cfg"], world["conn"]
    issue.save_issue(conn, "2026-11", "en", _doc(world["refs"]))
    commands.render_language(cfg, conn, "2026-11", "en", final=False, formats=("eml", "csv", "research", "bundle"))
    assert not (cfg.root / "issues" / "2026-11" / "bundle.zip").exists()
    issue.approve(conn, "2026-11", "copy", "en", "Editor")
    cfg.newsletter["image_base_url"] = "https://arappor.org/n/"
    commands.render_language(cfg, conn, "2026-11", "en", final=True, formats=("eml", "csv", "research", "bundle"))
    names = zipfile.ZipFile(cfg.root / "issues" / "2026-11" / "bundle.zip").namelist()
    assert "en/newsletter-preview.html" in names and "en/newsletter.html" in names


def test_docx_cites_records_as_text_and_has_cover_sources(world, tmp_path):
    from .helpers import add_article
    rec = add_article(world["conn"], "Writ petition filed", "arappor-record:WP 1234/2026", "2026-11-20T10:00:00+05:30",
                      publication="Arappor record", source_id="notes")
    d = _doc(world["refs"])
    d["cover"]["refs"] = [rec]
    _render(world)
    issue.save_issue(world["conn"], "2026-11", "en", d)
    path = docs.render_docx(world["conn"], world["cfg"], issue.load_issue(world["conn"], "2026-11", "en"),
                            world["out"] / "newsletter-images", tmp_path / "n.docx")
    dx = Document(path)
    assert not any(r.target_ref.startswith("arappor-record:") for r in dx.part.rels.values() if "hyperlink" in r.reltype)
    assert "Arappor record: WP 1234/2026" in "\n".join(p.text for p in dx.paragraphs)


def test_sources_csv_neutralises_spreadsheet_formulas(world, tmp_path):
    from .helpers import add_article
    add_article(world["conn"], "=HYPERLINK(\"http://evil\",\"click\")", "https://www.dtnext.in/f1",
                "2026-11-21T10:00:00+05:30", publication="+Pub")
    path = outputs.write_sources_csv(world["conn"], "2026-11", tmp_path / "s.csv")
    rows = {r["url"]: r for r in csv.DictReader(path.open(encoding="utf-8-sig"))}
    row = rows["https://www.dtnext.in/f1"]
    assert row["title"].startswith("'=HYPERLINK") and row["publication_or_platform"] == "'+Pub"
    assert all(not v.startswith(("=", "+", "-", "@")) for r in rows.values() for v in r.values() if v)


def _rpr_order_ok(xml_el):
    from docx.oxml.ns import qn
    order = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow",
             "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern",
             "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
             "em", "lang", "eastAsianLayout", "specVanish", "oMath"]
    bad = []
    for rpr in xml_el.iter(qn("w:rPr")):
        names = [c.tag.split("}")[1] for c in rpr]
        idx = [order.index(n) for n in names if n in order]
        if idx != sorted(idx) or len(set(names)) != len(names):
            bad.append(names)
    return bad


def test_docx_run_properties_follow_schema_order_and_dates_are_readable(world, tmp_path):
    issue.save_issue(world["conn"], "2026-11", "ta", _doc(world["refs"], "ta"))
    world["out"].mkdir(parents=True, exist_ok=True)
    from arappor.render import images
    images.prepare_images(world["conn"], world["cfg"], _doc(world["refs"], "ta"), world["out"], False)
    path = docs.render_docx(world["conn"], world["cfg"], issue.load_issue(world["conn"], "2026-11", "ta"),
                            world["out"] / "newsletter-images", tmp_path / "t.docx")
    d = Document(path)
    assert _rpr_order_ok(d.element) == []
    text = "\n".join(p.text for p in d.paragraphs)
    assert "2026-11-04" not in text and "4 நவம்பர்" in text


def test_compact_email_file_uses_the_spec_name(world, monkeypatch):
    from arappor import commands
    from arappor.render import email as remail
    monkeypatch.setattr(remail, "SIZE_LIMIT", 1000)
    cfg, conn = world["cfg"], world["conn"]
    issue.save_issue(conn, "2026-11", "en", _doc(world["refs"]))
    out, res, written = commands.render_language(cfg, conn, "2026-11", "en", final=False, formats=("csv",))
    assert written["compact"].name == "newsletter-email-compact.html" and written["compact"].exists()
    assert "newsletter-email-compact.html" in written["preview"].read_text(encoding="utf-8")
