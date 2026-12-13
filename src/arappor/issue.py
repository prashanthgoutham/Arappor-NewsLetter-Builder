"""Story selection and issue copy written by Claude: validation against the database, and the approval gates.

States per (month, language):  draft -> selection_approved -> copy_approved -> rendered
  Gate 1  approve(stage="selection")       both languages, after selection.json is saved
  Gate 2  approve(stage="copy", lang=...)  per language, after issue.<lang>.json is saved
Saving new copy after approval resets that language to selection_approved; saving a new selection resets both to draft.
"""
from __future__ import annotations

import json
from datetime import date, datetime

from .db import resolve_ref
from .normalize import IST

SECTIONS = ("major", "investigations", "civic", "government", "courts", "watch")
LANGS = ("en", "ta")


class IssueError(Exception):
    pass


def _now() -> str:
    return datetime.now(IST).replace(microsecond=0).isoformat()


def _story_ids(conn, month) -> set[int]:
    return {r[0] for r in conn.execute("select id from stories where month=?", (month,))}


def is_official(rec: dict) -> bool:
    return rec.get("kind") == "social" and bool(json.loads(rec.get("engagement") or "{}").get("official", True))


def _check_ref(conn, ref, where, errors, kind=None, official=False):
    rec = resolve_ref(conn, ref) if isinstance(ref, str) else None
    if rec is None:
        errors.append(f"{where}: unknown source ref {ref!r}")
    elif kind and rec["kind"] != kind:
        errors.append(f"{where}: {ref} is not a {kind} post")
    elif official and not is_official(rec):
        errors.append(f"{where}: {ref} is by @{rec.get('account')}, not an Arappor account; it can't be shown as Arappor's post")
    return rec


def validate_selection(conn, sel: dict) -> list[str]:
    errors: list[str] = []
    month = sel.get("month", "")
    ids = _story_ids(conn, month)
    if not ids:
        errors.append(f"no stories imported for month {month!r}")
    if sel.get("cover_story_id") not in ids:
        errors.append(f"cover_story_id {sel.get('cover_story_id')!r} is not a story of {month}")
    for key, story_ids in (sel.get("sections") or {}).items():
        if key not in SECTIONS:
            errors.append(f"unknown section {key!r} (use {', '.join(SECTIONS)})")
        for sid in story_ids:
            if sid not in ids:
                errors.append(f"section {key}: story {sid!r} is not a story of {month}")
    for ref in sel.get("social_refs", []):
        _check_ref(conn, ref, "social_refs", errors, kind="social", official=True)
    return errors


def _check_image(conn, ref, where, errors):
    if ref in (None, ""):
        return
    if isinstance(ref, str) and ref.startswith("img:"):
        row = conn.execute("select permitted from images where id=?", (ref[4:],)).fetchone()
        if row is None or not row["permitted"]:
            errors.append(f"{where}: image {ref} is not recorded as permitted")
        return
    rec = _check_ref(conn, ref, where, errors)
    if rec is None:
        return
    if rec["kind"] == "article":
        url = rec.get("image_url") or ""
        row = conn.execute("select permitted from images where url=?", (url,)).fetchone() if url else None
        if not url or row is None or not row["permitted"]:
            errors.append(f"{where}: {ref} uses a publisher's photo, which needs permission first "
                          f"(arappor image permit <url> --basis ...)")
    elif not is_official(rec):
        errors.append(f"{where}: post {ref} is by @{rec.get('account')}, not an Arappor account; its image can't be used")
    elif not rec.get("media_urls") and rec.get("platform") != "youtube":
        errors.append(f"{where}: post {ref} has no image")


def validate_issue(conn, doc: dict) -> list[str]:
    errors: list[str] = []
    month, lang = doc.get("month", ""), doc.get("language")
    if lang not in LANGS:
        errors.append(f"language must be one of {LANGS}, got {lang!r}")
    ids = _story_ids(conn, month)
    cover = doc.get("cover") or {}
    if cover.get("story_id") not in ids:
        errors.append(f"cover: story {cover.get('story_id')!r} is not a story of {month}")
    for f in ("headline", "intro"):
        if not cover.get(f):
            errors.append(f"cover: {f} is empty")
    if not cover.get("refs"):
        errors.append("cover: needs at least one source ref (cover.refs)")
    for ref in cover.get("refs", []):
        _check_ref(conn, ref, "cover", errors)
    _check_image(conn, cover.get("image_ref"), "cover", errors)
    seen_keys: set = set()
    for sec in doc.get("sections", []):
        key = sec.get("key")
        if key not in SECTIONS:
            errors.append(f"unknown section {key!r}")
        if key in seen_keys:
            errors.append(f"section {key} appears more than once; put all its stories in one entry")
        seen_keys.add(key)
        for st in sec.get("stories", []):
            sid = st.get("story_id")
            where = f"section {key} story {sid}"
            if sid not in ids:
                errors.append(f"{where}: not a story of {month}")
            if not st.get("refs"):
                errors.append(f"{where}: needs at least one source ref")
            for ref in st.get("refs", []):
                _check_ref(conn, ref, where, errors)
            for t in st.get("timeline", []):
                try:
                    date.fromisoformat(t.get("date", ""))
                except ValueError:
                    errors.append(f"{where}: timeline date {t.get('date')!r} is not YYYY-MM-DD")
                for ref in t.get("refs", []):
                    _check_ref(conn, ref, where + " timeline", errors)
            _check_image(conn, st.get("image_ref"), where, errors)
    for item in doc.get("social", []):
        _check_ref(conn, item.get("ref"), "social", errors, kind="social", official=True)
    return errors


def check_against_selection(doc: dict, sel: dict) -> list[str]:
    """The copy may only contain what gate 1 approved: same cover, section stories within the selection."""
    errors = []
    if (doc.get("cover") or {}).get("story_id") != sel.get("cover_story_id"):
        errors.append(f"cover: story {doc['cover'].get('story_id')!r} is not the approved cover story "
                      f"{sel.get('cover_story_id')!r}")
    for sec in doc.get("sections", []):
        allowed = set((sel.get("sections") or {}).get(sec.get("key"), []))
        for st in sec.get("stories", []):
            if st.get("story_id") not in allowed:
                errors.append(f"section {sec.get('key')}: story {st.get('story_id')!r} was not approved for this section")
    approved_social = set(sel.get("social_refs", []))
    for item in doc.get("social", []):
        if item.get("ref") not in approved_social:
            errors.append(f"social: {item.get('ref')} was not in the approved selection")
    return errors


# ---------------------------------------------------------------- state

def _row(conn, month, lang):
    conn.execute("insert or ignore into issues(month, language, status) values(?,?, 'draft')", (month, lang))
    return conn.execute("select * from issues where month=? and language=?", (month, lang)).fetchone()


def save_selection(conn, month: str, sel: dict) -> None:
    sel = {**sel, "month": month}
    errors = validate_selection(conn, sel)
    if errors:
        raise IssueError("; ".join(errors))
    conn.execute("delete from selections where month=?", (month,))
    rows = [(month, "cover", 0, sel["cover_story_id"])]
    for key, ids in sel.get("sections", {}).items():
        rows += [(month, key, i, sid) for i, sid in enumerate(ids)]
    conn.executemany("insert into selections(month,section,position,story_id) values(?,?,?,?)", rows)
    conn.execute("insert into selection_docs(month,json,saved_at) values(?,?,?) on conflict(month) do update set "
                 "json=excluded.json, saved_at=excluded.saved_at", (month, json.dumps(sel, ensure_ascii=False), _now()))
    for lang in LANGS:
        _row(conn, month, lang)
        conn.execute("update issues set status='draft', selection_approved_at=null, copy_approved_at=null "
                     "where month=? and language=?", (month, lang))
    conn.commit()


def load_selection(conn, month: str) -> dict | None:
    row = conn.execute("select json from selection_docs where month=?", (month,)).fetchone()
    return json.loads(row[0]) if row else None


def save_issue(conn, month: str, lang: str, doc: dict) -> None:
    doc = {**doc, "month": month, "language": lang}
    errors = validate_issue(conn, doc)
    if errors:
        raise IssueError("; ".join(errors))
    row = _row(conn, month, lang)
    if row["selection_approved_at"] is None:
        raise IssueError("the story selection must be approved first (gate 1: arappor approve <month> --stage selection)")
    errors = check_against_selection(doc, load_selection(conn, month) or {})
    if errors:
        raise IssueError("; ".join(errors))
    conn.execute("update issues set json=?, status='selection_approved', copy_approved_at=null where month=? and language=?",
                 (json.dumps(doc, ensure_ascii=False), month, lang))
    conn.commit()


def load_issue(conn, month: str, lang: str) -> dict | None:
    row = conn.execute("select json from issues where month=? and language=?", (month, lang)).fetchone()
    return json.loads(row[0]) if row and row[0] else None


def approve(conn, month: str, stage: str, lang: str | None, by: str) -> None:
    if stage == "selection":
        if load_selection(conn, month) is None:
            raise IssueError("no selection saved for this month (arappor select save <month>)")
        for l in LANGS:
            _row(conn, month, l)
            conn.execute("update issues set status='selection_approved', selection_approved_at=?, approved_by=? "
                         "where month=? and language=?", (_now(), by, month, l))
    elif stage == "copy":
        if lang not in LANGS:
            raise IssueError("copy approval needs --lang en or --lang ta")
        row = _row(conn, month, lang)
        if row["selection_approved_at"] is None:
            raise IssueError("the story selection must be approved before the copy")
        if not row["json"]:
            raise IssueError(f"no {lang} copy saved yet (arappor issue save <month> {lang})")
        conn.execute("update issues set status='copy_approved', copy_approved_at=?, approved_by=? where month=? and language=?",
                     (_now(), by, month, lang))
    else:
        raise IssueError(f"unknown stage {stage!r}")
    conn.commit()


def reset_all(conn, month: str) -> None:
    """Stories changed: every approval for the month is void."""
    conn.execute("update issues set status='draft', selection_approved_at=null, copy_approved_at=null where month=?", (month,))
    conn.commit()


def mark_rendered(conn, month: str, lang: str) -> None:
    conn.execute("update issues set status='rendered' where month=? and language=? and status='copy_approved'", (month, lang))
    conn.commit()


def status(conn, month: str) -> dict[str, dict]:
    out = {}
    for lang in LANGS:
        row = _row(conn, month, lang)
        out[lang] = {k: row[k] for k in ("status", "selection_approved_at", "copy_approved_at", "approved_by")}
        out[lang]["has_copy"] = bool(row["json"])
    conn.commit()
    return out
