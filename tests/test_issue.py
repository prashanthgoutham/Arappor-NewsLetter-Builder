import json

import pytest

from arappor import cluster, issue, period

from .helpers import add_article, add_post


@pytest.fixture
def seeded(conn, tmp_path):
    a = add_article(conn, "Arappor complaint on STP tender", "https://a.in/9", "2026-11-04T10:00:00+05:30", mentions=1)
    b = add_article(conn, "Board replies to complaint", "https://b.in/9", "2026-11-10T10:00:00+05:30")
    s = add_post(conn, "Our complaint today", "https://x.com/Arappor/status/9", "2026-11-04T12:00:00+05:30")
    cluster.build_events(conn, "2026-11")
    p = tmp_path / "stories.json"
    p.write_text(json.dumps([
        {"id": 1, "title": "STP tender", "status": "under_investigation", "summary": "", "event_ids": [],
         "timeline": [{"date": "2026-11-04", "stage": "investigation", "text": "complaint", "ref": a}]},
        {"id": 2, "title": "Other", "status": "concluded", "summary": "", "event_ids": [], "timeline": []},
    ]), encoding="utf-8")
    period.import_stories(conn, "2026-11", p)
    return {"a": a, "b": b, "s": s}


def sel(refs):
    return {"month": "2026-11", "cover_story_id": 1, "sections": {"major": [1], "investigations": [2]}, "social_refs": [refs["s"]]}


def story(sid, refs, **kw):
    d = {"story_id": sid, "kicker": "k", "headline": "h", "summary": "s", "body": ["p"], "arappor_highlighted": "",
         "media_reported": "", "latest": "", "timeline": [], "image_ref": None, "refs": refs}
    d.update(kw)
    return d


def doc(refs, lang="en", **over):
    d = {"month": "2026-11", "language": lang,
         "cover": {"story_id": 1, "headline": "H", "dek": "D", "intro": "I", "image_ref": None, "refs": [refs["a"]]},
         "sections": [{"key": "major", "stories": [story(1, [refs["a"], refs["b"]])]},
                      {"key": "investigations", "stories": [story(2, [refs["a"]])]}],
         "social": [{"ref": refs["s"], "context": "c"}], "editor_note": ""}
    d.update(over)
    return d


def test_validate_selection_ok_and_unknown_story(conn, seeded):
    assert issue.validate_selection(conn, sel(seeded)) == []
    bad = sel(seeded)
    bad["sections"]["civic"] = [77]
    bad["social_refs"] = [seeded["a"]]
    errs = " ".join(issue.validate_selection(conn, bad))
    assert "77" in errs and seeded["a"] in errs


def test_validate_issue_unknown_ref_named(conn, seeded):
    d = doc(seeded)
    d["sections"][0]["stories"][0]["refs"].append("a999")
    d["sections"][0]["stories"][0]["timeline"] = [{"date": "2026-11-04", "text": "x", "refs": ["s999"]}]
    errs = " ".join(issue.validate_issue(conn, d))
    assert "a999" in errs and "s999" in errs


def test_validate_story_without_refs_rejected(conn, seeded):
    d = doc(seeded)
    d["sections"][1]["stories"][0]["refs"] = []
    assert any("story 2" in e and "source" in e for e in issue.validate_issue(conn, d))


def test_validate_publisher_image_needs_permission(conn, seeded):
    d = doc(seeded)
    d["cover"]["image_ref"] = seeded["a"]  # an article's (publisher's) photo
    assert any("permission" in e for e in issue.validate_issue(conn, d))
    d["cover"]["image_ref"] = seeded["s"]  # Arappor's own post, but this one has no media
    assert any("no image" in e for e in issue.validate_issue(conn, d))
    conn.execute("update social_posts set media_urls='https://pbs.twimg.com/media/x.jpg' where id=?", (int(seeded["s"][1:]),))
    assert issue.validate_issue(conn, d) == []  # Arappor's own post media is fine


def test_copy_approval_requires_selection(conn, seeded):
    issue.save_selection(conn, "2026-11", sel(seeded))
    with pytest.raises(issue.IssueError, match="selection"):
        issue.save_issue(conn, "2026-11", "en", doc(seeded))
    with pytest.raises(issue.IssueError, match="selection"):
        issue.approve(conn, "2026-11", "copy", "en", "Editor")
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    issue.save_issue(conn, "2026-11", "en", doc(seeded))
    issue.approve(conn, "2026-11", "copy", "en", "Editor")
    assert issue.status(conn, "2026-11")["en"]["status"] == "copy_approved"


def test_resave_resets_copy_approval(conn, seeded):
    issue.save_selection(conn, "2026-11", sel(seeded))
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    issue.save_issue(conn, "2026-11", "en", doc(seeded))
    issue.approve(conn, "2026-11", "copy", "en", "Editor")
    issue.save_issue(conn, "2026-11", "en", doc(seeded, editor_note="changed"))
    st = issue.status(conn, "2026-11")["en"]
    assert st["status"] == "selection_approved" and st["copy_approved_at"] is None


def test_approval_per_language(conn, seeded):
    issue.save_selection(conn, "2026-11", sel(seeded))
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    issue.save_issue(conn, "2026-11", "en", doc(seeded))
    issue.save_issue(conn, "2026-11", "ta", doc(seeded, lang="ta"))
    issue.approve(conn, "2026-11", "copy", "en", "Editor")
    st = issue.status(conn, "2026-11")
    assert st["en"]["status"] == "copy_approved" and st["ta"]["status"] == "selection_approved"


def test_changing_selection_resets_both_languages(conn, seeded):
    issue.save_selection(conn, "2026-11", sel(seeded))
    issue.approve(conn, "2026-11", "selection", None, "Editor")
    issue.save_selection(conn, "2026-11", sel(seeded))
    assert issue.status(conn, "2026-11")["en"]["status"] == "draft"


def test_save_selection_writes_selections_rows(conn, seeded):
    issue.save_selection(conn, "2026-11", sel(seeded))
    rows = conn.execute("select section, position, story_id from selections where month='2026-11' order by section").fetchall()
    assert [tuple(r) for r in rows] == [("cover", 0, 1), ("investigations", 0, 2), ("major", 0, 1)]


def _gate1(conn, refs):
    issue.save_selection(conn, "2026-11", sel(refs))
    issue.approve(conn, "2026-11", "selection", None, "Editor")


def test_issue_must_match_approved_selection(conn, seeded):
    """I2: the copy may only contain what gate 1 approved."""
    _gate1(conn, seeded)
    d = doc(seeded)
    d["cover"]["story_id"] = 2
    d["sections"].append({"key": "courts", "stories": [story(2, [seeded["a"]])]})
    with pytest.raises(issue.IssueError) as e:
        issue.save_issue(conn, "2026-11", "en", d)
    assert "cover" in str(e.value) and "courts" in str(e.value)


def test_duplicate_section_keys_rejected(conn, seeded):
    d = doc(seeded)
    d["sections"].append({"key": "major", "stories": [story(1, [seeded["a"]])]})
    assert any("more than once" in e for e in issue.validate_issue(conn, d))


def test_stories_reimport_resets_approvals(conn, seeded, tmp_path):
    _gate1(conn, seeded)
    p = tmp_path / "again.json"
    p.write_text(json.dumps([{"id": 1, "title": "STP", "status": "concluded", "event_ids": [], "timeline": []},
                             {"id": 2, "title": "Other", "status": "concluded", "event_ids": [], "timeline": []}]), encoding="utf-8")
    period.import_stories(conn, "2026-11", p)
    assert issue.status(conn, "2026-11")["en"]["status"] == "draft"


def test_cover_needs_source_refs(conn, seeded):
    """I4: the cover is the most claim-heavy prose; it needs its own source links."""
    d = doc(seeded)
    d["cover"]["refs"] = []
    assert any("cover" in e and "source" in e for e in issue.validate_issue(conn, d))
    d["cover"]["refs"] = ["a999"]
    assert any("a999" in e for e in issue.validate_issue(conn, d))


def test_non_official_posts_rejected_as_arappor_social(conn, seeded):
    """I8: posts by other accounts can't appear as Arappor's posts or be credited to Arappor."""
    other = add_post(conn, "Someone else's video", "https://www.youtube.com/watch?v=zzzzzzzz", "2026-11-05T10:00:00+05:30",
                     platform="youtube", account="OtherChannel", official=False)
    bad = sel(seeded)
    bad["social_refs"] = [other]
    assert any(other in e and "Arappor" in e for e in issue.validate_selection(conn, bad))
    d = doc(seeded)
    d["social"] = [{"ref": other, "context": "x"}]
    d["cover"]["image_ref"] = other
    errs = " ".join(issue.validate_issue(conn, d))
    assert errs.count(other) >= 2
