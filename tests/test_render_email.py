import json
import re

import pytest

from arappor import cluster, issue, period
from arappor.render import email as remail
from arappor.render.emailsafe import check_email_html

from .helpers import add_article, add_post

SECTIONS = ("major", "investigations", "civic", "government", "courts")


def _story(sid, refs, **kw):
    d = {"story_id": sid, "kicker": "Water and sewage", "headline": f"Headline {sid}", "summary": f"Summary {sid}",
         "body": [f"Body paragraph for story {sid}."], "arappor_highlighted": "Arappor found X.",
         "media_reported": "The Hindu reported Y.", "latest": "Pending.",
         "timeline": [{"date": "2026-11-04", "text": "Complaint filed", "refs": refs[:1]}], "image_ref": None, "refs": refs}
    d.update(kw)
    return d


@pytest.fixture
def world(conn, cfg, tmp_path, monkeypatch):
    refs = {
        "a": add_article(conn, "Arappor complaint on STP tender", "https://www.thehindu.com/a1", "2026-11-04T10:00:00+05:30", mentions=1),
        "b": add_article(conn, "Board replies", "https://www.dtnext.in/b1", "2026-11-10T10:00:00+05:30", publication="DT Next"),
        "c": add_article(conn, "Uncited relevant story", "https://www.dtnext.in/c1", "2026-11-12T10:00:00+05:30", publication="DT Next"),
        "s": add_post(conn, "Watch our new video on the STP tender", "https://www.youtube.com/watch?v=WoDnpsL433o",
                      "2026-11-05T10:00:00+05:30", platform="youtube"),
    }
    cluster.build_events(conn, "2026-11")
    stories = [{"id": i, "title": f"S{i}", "status": "under_investigation", "summary": "", "event_ids": [],
                "timeline": [{"date": "2026-11-10", "stage": "govt_response", "text": "reply", "ref": refs["b"]}]} for i in range(1, 6)]
    p = tmp_path / "stories.json"
    p.write_text(json.dumps(stories), encoding="utf-8")
    period.import_stories(conn, "2026-11", p)
    issue.save_selection(conn, "2026-11", {"cover_story_id": 1, "sections": {k: [i + 1] for i, k in enumerate(SECTIONS)},
                                           "social_refs": [refs["s"]]})
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    cfg.root = tmp_path
    (tmp_path / "assets").mkdir()
    from PIL import Image
    Image.new("RGB", (400, 400), (165, 10, 5)).save(tmp_path / "assets" / "arappor-logo.webp")
    cfg.newsletter["logo"] = "assets/arappor-logo.webp"
    cfg.newsletter["contact_email"] = "contact@example.org"
    monkeypatch.setattr(remail.images, "download", lambda url: _jpeg())
    return {"conn": conn, "cfg": cfg, "refs": refs, "out": tmp_path / "out"}


def _jpeg():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (480, 360), (40, 40, 40)).save(buf, "JPEG")
    return buf.getvalue()


def _doc(refs, lang="en", sections=SECTIONS):
    return {"month": "2026-11", "language": lang,
            "cover": {"story_id": 1, "kicker": "Cover story", "headline": "The cover headline", "dek": "Dek line",
                      "intro": "First paragraph.\n\nSecond paragraph.", "image_ref": refs["s"],
                      "refs": [refs["a"], refs["s"]]},
            "sections": [{"key": k, "stories": [_story(SECTIONS.index(k) + 1, [refs["a"], refs["b"]])]} for k in sections],
            "social": [{"ref": refs["s"], "context": "Our video explainer"}], "editor_note": ""}


def _render(w, lang="en", sections=SECTIONS, final=False, approve=False):
    issue.save_issue(w["conn"], "2026-11", lang, _doc(w["refs"], lang, sections))
    if approve:
        issue.approve(w["conn"], "2026-11", "copy", lang, "Editor")
    return remail.render_email(w["conn"], w["cfg"], "2026-11", lang, final=final, outdir=w["out"])


def test_masthead_logo_and_both_titles_top(world):
    html = _render(world).html
    logo = html.index('alt="Arappor Iyakkam logo"')
    cover = html.index("<!-- cover -->")
    assert logo < cover
    assert html.index("Your Arappor – Last Month") < cover
    assert html.index("உங்கள் அறப்போர் – கடந்த மாதம்") < cover
    assert "November 2026" in html[:cover]


def test_tamil_edition_title_order_and_lang_attr(world):
    html = _render(world, lang="ta").html
    assert '<html lang="ta"' in html
    assert html.index("உங்கள் அறப்போர் – கடந்த மாதம்") < html.index("Your Arappor – Last Month")
    assert "நவம்பர் 2026" in html
    assert "Nirmala UI" in html


def _order(html):
    return [m for m in re.findall(r"<!-- (section:\w+|donation) -->", html) if m != "section:directory"]


def test_donation_in_middle_with_link(world):
    html = _render(world).html  # major, investigations, civic, government, courts + social = 6 sections
    order = _order(html)
    assert order.index("donation") == 3  # after the 3rd of 6
    assert "https://donate.arappor.org" in html
    html2 = _render(world, sections=("major",)).html  # major + social = 2 sections
    assert _order(html2) == ["section:major", "donation", "section:social"]


def test_empty_sections_are_omitted(world):
    html = _render(world, sections=("major", "courts")).html
    assert "section:civic" not in html and "Chennai &amp; Tamil Nadu Civic Watch" not in html


def test_all_story_links_resolve_to_db_urls(world):
    html = _render(world).html
    hrefs = set(re.findall(r'href="([^"]+)"', html))
    allowed_prefix = ("https://donate.arappor.org", "mailto:", "https://twitter.com/", "https://www.facebook.com/",
                      "https://www.instagram.com/", "https://www.youtube.com/", "https://arappor.org", "#")
    db_urls = {r[0] for r in world["conn"].execute("select canonical_url from articles")} | \
              {r[0] for r in world["conn"].execute("select post_url from social_posts")}
    for h in hrefs:
        assert h in db_urls or h.startswith(allowed_prefix), h
    assert "https://www.thehindu.com/a1" in hrefs and "https://www.dtnext.in/b1" in hrefs


def test_directory_lists_uncited_items(world):
    html = _render(world).html
    d = html.index("<!-- section:directory -->")
    assert "https://www.dtnext.in/c1" in html[d:]


def test_numbers_match_month_numbers(world):
    html = _render(world).html
    nums = period.month_numbers(world["conn"], "2026-11")
    block = html[html.index("<!-- numbers -->"):html.index("<!-- /numbers -->")]
    for key, label in world["cfg"].newsletter["strings"]["en"]["numbers"].items():
        assert re.search(rf"{re.escape(label.replace('&', '&amp;'))}</td>\s*<td[^>]*>{nums[key]}<", block), key


def test_final_requires_image_base_url(world):
    with pytest.raises(remail.RenderError, match="image_base_url"):
        _render(world, final=True, approve=True)
    world["cfg"].newsletter["image_base_url"] = "https://arappor.org/wp-content/uploads/newsletter/2026-11/"
    with pytest.raises(remail.RenderError, match="approved"):
        _render(world, final=True)
    res = _render(world, final=True, approve=True)
    srcs = re.findall(r'<img[^>]+src="([^"]+)"', res.html)
    assert srcs and all(s.startswith("https://arappor.org/wp-content/uploads/newsletter/2026-11/") for s in srcs)


def test_draft_uses_local_images(world):
    res = _render(world)
    srcs = re.findall(r'<img[^>]+src="([^"]+)"', res.html)
    assert all(s.startswith("../newsletter-images/") for s in srcs)
    assert (world["out"] / "newsletter-images" / "attribution.json").exists()
    assert any("image_base_url" in w for w in res.warnings)


def test_compact_produced_over_100kb(world, monkeypatch):
    monkeypatch.setattr(remail, "SIZE_LIMIT", 1000)
    world["cfg"].newsletter["issue_base_url"] = "https://arappor.org/newsletter/2026-11"
    res = _render(world)
    assert res.compact_html is not None
    assert "https://arappor.org/newsletter/2026-11/en/newsletter.html#story-2" in res.compact_html
    assert "Body paragraph for story 2." not in res.compact_html
    monkeypatch.setattr(remail, "SIZE_LIMIT", 10_000_000)
    assert _render(world).compact_html is None


def test_rendered_email_passes_emailsafe(world):
    world["cfg"].newsletter["image_base_url"] = "https://arappor.org/n/"
    for lang in ("en", "ta"):
        res = _render(world, lang=lang, final=True, approve=True)
        assert check_email_html(res.html, final=True) == [], lang


def test_preview_has_copy_buttons_and_embeds_email(world):
    res = _render(world)
    page = remail.render_preview(res, "2026-11", "en", {"pdf": "newsletter.pdf"})
    assert "Copy newsletter" in page and "Copy HTML source" in page and "srcdoc=" in page
    assert "newsletter.pdf" in page


def test_permitted_publisher_photo_can_be_used(world):
    conn, a = world["conn"], world["refs"]["a"]
    conn.execute("update articles set image_url='https://img.thehindu.com/p.jpg' where id=?", (int(a[1:]),))
    d = _doc(world["refs"])
    d["cover"]["image_ref"] = a
    assert any("permission" in e for e in issue.validate_issue(conn, d))
    remail.images.permit(conn, "https://img.thehindu.com/p.jpg", basis="Licensed from The Hindu, email 2 Dec",
                         attribution="Photo: The Hindu", alt="Sewage outfall")
    assert issue.validate_issue(conn, d) == []
    issue.save_issue(conn, "2026-11", "en", d)
    html = remail.render_email(conn, world["cfg"], "2026-11", "en", final=False, outdir=world["out"]).html
    assert "Photo: The Hindu" in html and 'alt="Sewage outfall"' in html


# ---------------------------------------------------------------- final-review fixes

def test_draft_is_visibly_marked_and_final_is_not(world):
    """I3: an unapproved edition must not look sendable."""
    draft = _render(world)
    assert "DRAFT" in draft.html and draft.subject.startswith("[DRAFT]")
    world["cfg"].newsletter["image_base_url"] = "https://arappor.org/n/"
    final = _render(world, final=True, approve=True)
    assert "DRAFT" not in final.html and not final.subject.startswith("[DRAFT]")


def test_cover_has_source_links(world):
    """I4"""
    html = _render(world).html
    cover = html[html.index("<!-- cover -->"):html.index("<!-- numbers -->")]
    assert 'href="https://www.thehindu.com/a1"' in cover


def test_arappor_record_refs_render_as_text_not_links(world):
    """I5: notes entries without a web link are cited as 'Arappor record', not as dead links."""
    from .helpers import add_article
    rec = add_article(world["conn"], "Writ petition filed", "arappor-record:WP 1234/2026", "2026-11-20T10:00:00+05:30",
                      publication="Arappor record", source_id="notes")
    d = _doc(world["refs"])
    d["sections"][0]["stories"][0]["refs"].append(rec)
    issue.save_issue(world["conn"], "2026-11", "en", d)
    html = remail.render_email(world["conn"], world["cfg"], "2026-11", "en", final=False, outdir=world["out"]).html
    assert 'href="arappor-record:' not in html
    assert "Arappor record: WP 1234/2026" in html


def test_layout_is_fluid_without_style_block(world):
    """I6: Gmail strips <style> on paste; the wrapper must still shrink and social cards must not sit side by side."""
    html = _render(world).html
    no_style = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
    assert re.search(r'class="wrap" style="width:100%;max-width:600px', no_style)
    assert 'width="50%"' not in no_style


def test_coloured_panels_have_bgcolor_for_outlook(world):
    html = _render(world).html
    assert 'bgcolor="#A50A05"' in html and 'bgcolor="#5C0603"' in html


def test_non_official_thumbnail_is_credited_to_its_account(world):
    from arappor.render import images
    world["conn"].execute("update social_posts set account='SomeChannel' where id=?", (int(world["refs"]["s"][1:]),))
    src = images._source_for(world["conn"], world["refs"]["s"])
    assert "SomeChannel" in src[1]


def test_preview_offers_compact_copy_when_over_limit(world, monkeypatch):
    monkeypatch.setattr(remail, "SIZE_LIMIT", 1000)
    res = _render(world)
    page = remail.render_preview(res, "2026-11", "en", {})
    assert "Copy compact newsletter" in page


def test_directory_refs_choose_what_the_directory_lists(world):
    """The editor picks the directory; without a list it falls back to every uncited relevant item."""
    conn, refs = world["conn"], world["refs"]
    sel = issue.load_selection(conn, "2026-11")
    sel["directory_refs"] = []
    issue.save_selection(conn, "2026-11", sel)
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    html = _render(world).html
    assert "https://www.dtnext.in/c1" not in html and "<!-- section:directory -->" not in html
    sel["directory_refs"] = [refs["c"]]
    issue.save_selection(conn, "2026-11", sel)
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    html = _render(world).html
    assert "https://www.dtnext.in/c1" in html[html.index("<!-- section:directory -->"):]


def test_numbers_count_official_posts_and_covered_reports(world):
    conn, refs = world["conn"], world["refs"]
    from .helpers import add_post
    add_post(conn, "someone else", "https://x.com/other/status/1", "2026-11-09T10:00:00+05:30", account="other", official=False)
    sel = issue.load_selection(conn, "2026-11")
    sel["directory_refs"] = [refs["c"]]
    issue.save_selection(conn, "2026-11", sel)
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    issue.save_issue(conn, "2026-11", "en", _doc(refs))
    nums = period.month_numbers(conn, "2026-11")
    assert nums["social_posts"] == 1  # Arappor's own post only
    assert nums["articles"] == 3      # a, b cited in the issue + c in the directory


def test_directory_refs_must_exist(world):
    sel = issue.load_selection(world["conn"], "2026-11")
    sel["directory_refs"] = ["a999"]
    assert any("a999" in e for e in issue.validate_selection(world["conn"], sel))


def test_letterbox_bars_are_trimmed_from_thumbnails(tmp_path):
    """YouTube hqdefault thumbnails are 4:3 with black bars around a 16:9 picture."""
    import io
    from PIL import Image
    from arappor.render import images
    im = Image.new("RGB", (480, 360), (0, 0, 0))
    im.paste(Image.new("RGB", (480, 270), (200, 30, 30)), (0, 45))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=95)
    out = tmp_path / "t.jpg"
    assert images._save_jpeg(buf.getvalue(), out) == (480, 270)
    plain = io.BytesIO(); Image.new("RGB", (400, 300), (10, 10, 10)).save(plain, "JPEG")
    assert images._save_jpeg(plain.getvalue(), out) == (400, 300)  # a dark photo is not cropped away


def test_directory_shows_editor_picks_even_if_not_keyword_relevant(world):
    conn = world["conn"]
    extra = add_article(conn, "Why open tenders matter", "https://www.vikatan.com/x1", "2026-11-20T10:00:00+05:30",
                        relevant=0, publication="Vikatan")
    sel = issue.load_selection(conn, "2026-11")
    sel["directory_refs"] = [extra]
    issue.save_selection(conn, "2026-11", sel)
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    html = _render(world).html
    assert "https://www.vikatan.com/x1" in html[html.index("<!-- section:directory -->"):]


def test_render_refuses_script_links(world):
    conn, refs = world["conn"], world["refs"]
    conn.execute("update social_posts set post_url='javascript:alert(1)' where id=?", (int(refs["s"][1:]),))
    conn.commit()
    with pytest.raises(remail.RenderError, match="javascript:"):
        _render(world)


def test_tamil_compact_links_to_the_tamil_issue(world, monkeypatch):
    monkeypatch.setattr(remail, "SIZE_LIMIT", 1000)
    world["cfg"].newsletter["issue_base_url"] = "https://arappor.org/newsletter/2026-11/"
    res = _render(world, lang="ta")
    assert "https://arappor.org/newsletter/2026-11/ta/newsletter.html#story-2" in res.compact_html
    assert "/en/newsletter.html" not in res.compact_html


def test_final_render_needing_a_compact_email_requires_issue_base_url(world, monkeypatch):
    monkeypatch.setattr(remail, "SIZE_LIMIT", 1000)
    world["cfg"].newsletter["image_base_url"] = "https://arappor.org/img/"
    with pytest.raises(remail.RenderError, match="issue_base_url"):
        _render(world, final=True, approve=True)
