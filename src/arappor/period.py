"""Reporting periods, the Claude hand-off export, story import and the month-in-numbers counts."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from .db import resolve_ref
from .normalize import IST

STATUSES = {"pending", "concluded", "under_investigation", "unresolved"}
STAGES = {"investigation", "coverage", "govt_response", "court", "development", "status"}
ONGOING = ("pending", "under_investigation", "unresolved")


def period_bounds(month: str) -> tuple[datetime, datetime]:
    """Half-open [start, end) of a calendar month in Asia/Kolkata."""
    y, m = map(int, month.split("-"))
    start = datetime(y, m, 1, tzinfo=IST)
    end = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1, tzinfo=IST)
    return start, end


def _bounds(month):
    s, e = period_bounds(month)
    return s.isoformat(), e.isoformat()


def _article_item(r) -> dict:
    return {"ref": f"a{r['id']}", "kind": "article", "title": r["title"], "publication": r["publication"],
            "url": r["canonical_url"] or r["url"], "published_at": r["published_at"], "description": r["description"] or "",
            "author": r["author"] or "", "topics": r["topics"] or "", "locations": r["locations"] or "",
            "language": r["language"] or "en", "via": r["via"],
            "arappor": bool(r["mentions_arappor"]) or r["source_kind"] == "arappor" or r["publication"] == "Arappor record",
            "link_status": r["canonical_status"],
    }


def articles_by_ref(conn, refs) -> list[dict]:
    """Period-style items for chosen article refs, whether or not the keyword filter marked them relevant."""
    ids = [int(r[1:]) for r in refs if isinstance(r, str) and r.startswith("a") and r[1:].isdigit()]
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [_article_item(r) for r in conn.execute(
        f"select a.*, so.kind as source_kind from articles a left join sources so on so.id=a.source_id where a.id in ({q})", ids)]


def period_items(conn, month: str) -> list[dict]:
    """Relevant articles and all social posts of the month, Arappor's own first, then by date."""
    s, e = _bounds(month)
    items: list[dict] = []
    for r in conn.execute("select a.*, so.kind as source_kind from articles a left join sources so on so.id=a.source_id "
                          "where a.relevant=1 and a.published_at>=? and a.published_at<?", (s, e)):
        items.append(_article_item(r))
    for r in conn.execute("select * from social_posts where published_at>=? and published_at<?", (s, e)):
        eng = json.loads(r["engagement"] or "{}")
        items.append({
            "ref": f"s{r['id']}", "kind": "social", "platform": r["platform"], "account": r["account"],
            "title": (r["text"] or "").split("\n")[0][:160], "text": r["text"] or "", "url": r["post_url"],
            "published_at": r["published_at"], "media": r["media_urls"] or "",
            "linked_urls": json.loads(r["linked_urls"] or "[]"), "arappor": bool(eng.get("official", True)),
            "engagement": {k: v for k, v in eng.items() if k != "official"},
        })
    items.sort(key=lambda i: (not i["arappor"], i["published_at"] or ""))
    return items


def export_period(conn, month: str, out: Path) -> Path:
    items = period_items(conn, month)
    event_of = {r["ref"]: r["event_id"] for r in conn.execute(
        "select ei.ref, ei.event_id from event_items ei join events e on e.id=ei.event_id where e.month=?", (month,))}
    groups: dict[int, list[str]] = {}
    for it in items:
        it["event_id"] = event_of.get(it["ref"])
        if it["event_id"] is not None:
            groups.setdefault(it["event_id"], []).append(it["ref"])
    data = {
        "month": month,
        "counts": {"articles": sum(i["kind"] == "article" for i in items), "social": sum(i["kind"] == "social" for i in items)},
        "items": items,
        "multi_source_events": [{"event_id": k, "refs": v} for k, v in groups.items() if len(v) > 1],
    }
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def import_stories(conn, month: str, path: Path) -> int:
    stories = json.loads(Path(path).read_text(encoding="utf-8"))
    events = {r[0] for r in conn.execute("select id from events where month=?", (month,))}
    errors: list[str] = []
    seen: set[int] = set()
    for st in stories:
        sid = st.get("id")
        if not isinstance(sid, int) or sid in seen:
            errors.append(f"story id must be a unique integer: {sid!r}")
        seen.add(sid)
        if st.get("status") not in STATUSES:
            errors.append(f"story {sid}: status {st.get('status')!r} not one of {sorted(STATUSES)}")
        for ev in st.get("event_ids", []):
            if ev not in events:
                errors.append(f"story {sid}: event_id {ev} is not an event of {month}")
        for t in st.get("timeline", []):
            if t.get("stage") not in STAGES:
                errors.append(f"story {sid}: stage {t.get('stage')!r} not one of {sorted(STAGES)}")
            try:
                date.fromisoformat(t.get("date", ""))
            except ValueError:
                errors.append(f"story {sid}: bad date {t.get('date')!r}")
            if t.get("ref") and resolve_ref(conn, t["ref"]) is None:
                errors.append(f"story {sid}: unknown source ref {t['ref']}")
    if errors:
        raise ValueError("; ".join(errors))
    conn.execute("delete from stories where month=?", (month,))
    conn.execute("delete from story_events where month=?", (month,))
    conn.execute("delete from timeline where month=?", (month,))
    for st in stories:
        conn.execute("insert into stories(month,id,title,status,summary) values(?,?,?,?,?)",
                     (month, st["id"], st.get("title", ""), st["status"], st.get("summary", "")))
        conn.executemany("insert into story_events(month,story_id,event_id) values(?,?,?)",
                         [(month, st["id"], ev) for ev in st.get("event_ids", [])])
        conn.executemany("insert into timeline(month,story_id,date,stage,text,ref) values(?,?,?,?,?,?)",
                         [(month, st["id"], t["date"], t["stage"], t.get("text", ""), t.get("ref")) for t in st.get("timeline", [])])
    conn.commit()
    from .issue import reset_all
    reset_all(conn, month)  # statuses and timelines feed the issue and its numbers: approvals must be given again
    return len(stories)


def _covered_articles(conn, month, s, e) -> int:
    """Articles the issue covers (cited + the editor's directory picks); before that is chosen, all relevant ones."""
    row = conn.execute("select json from selection_docs where month=?", (month,)).fetchone()
    sel = json.loads(row[0]) if row else {}
    if sel.get("directory_refs") is None:
        return conn.execute("select count(*) from articles where relevant=1 and published_at>=? and published_at<?", (s, e)).fetchone()[0]
    refs = set(sel["directory_refs"])
    for (doc,) in conn.execute("select json from issues where month=? and json is not null", (month,)):
        d = json.loads(doc)
        refs.update((d.get("cover") or {}).get("refs", []))
        for sec in d.get("sections", []):
            for st in sec.get("stories", []):
                refs.update(st.get("refs", []))
                for t in st.get("timeline", []):
                    refs.update(t.get("refs", []))
    return sum(1 for r in refs if r.startswith("a"))


def month_numbers(conn, month: str) -> dict[str, int]:
    s, e = _bounds(month)
    d0, d1 = s[:10], e[:10]
    one = lambda sql, args: conn.execute(sql, args).fetchone()[0]  # noqa: E731
    selected = "(select distinct story_id from selections where month=?)"
    official = sum(1 for (eng,) in conn.execute("select engagement from social_posts where published_at>=? and published_at<?", (s, e))
                   if json.loads(eng or "{}").get("official", True))
    return {
        "social_posts": official,
        "articles": _covered_articles(conn, month, s, e),
        "stories": one(f"select count(*) from {selected}", (month,)),
        "govt_responses": one(f"select count(*) from timeline where month=? and stage='govt_response' and date>=? and date<? "
                              f"and story_id in {selected}", (month, d0, d1, month)),
        "court_developments": one(f"select count(*) from timeline where month=? and stage='court' and date>=? and date<? "
                                  f"and story_id in {selected}", (month, d0, d1, month)),
        "ongoing": one(f"select count(*) from stories where month=? and status in {ONGOING} and id in {selected}", (month, month)),
    }
