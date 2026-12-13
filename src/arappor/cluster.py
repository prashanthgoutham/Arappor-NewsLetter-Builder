"""Group a month's items into events: duplicates, syndicated copies and posts linking to the same article.

The script only proposes events. Claude decides which events form a story, and says why.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from .normalize import canonical_url, hamming, parse_date
from .period import period_bounds

MAX_HAMMING = 10  # title SimHash distance treated as the same report
MAX_DAYS_APART = 2  # copies of one report appear within a couple of days
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _same_report(a: dict, b: dict) -> bool:
    """Similar titles are one report only if published close together and quoting the same figures.

    This keeps templated headlines ("Power shutdown on November 5 …" / "… November 12 …") apart.
    """
    if hamming(a["fp"], b["fp"]) > MAX_HAMMING:
        return False
    if a["when"] and b["when"] and abs((a["when"] - b["when"]).total_seconds()) > MAX_DAYS_APART * 86400:
        return False
    return set(_NUM.findall(a["title"])) == set(_NUM.findall(b["title"]))


class _UF:
    def __init__(self):
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def build_events(conn, month: str) -> int:
    start, end = period_bounds(month)
    s, e = start.isoformat(), end.isoformat()
    arts = conn.execute("select id, url, canonical_url, fingerprint, title, published_at from articles where relevant=1 "
                        "and published_at>=? and published_at<?", (s, e)).fetchall()
    posts = conn.execute("select id, linked_urls from social_posts where published_at>=? and published_at<?", (s, e)).fetchall()
    uf = _UF()
    by_url: dict[str, str] = {}
    fps: list[dict] = []
    for a in arts:
        ref = f"a{a['id']}"
        uf.find(ref)
        for u in {a["canonical_url"], canonical_url(a["url"]) if (a["url"] or "").startswith("http") else a["url"]}:
            if u:
                if u in by_url:
                    uf.union(ref, by_url[u])
                by_url[u] = ref
        if a["fingerprint"]:
            fps.append({"ref": ref, "fp": int(a["fingerprint"]), "title": a["title"] or "",
                        "when": parse_date(a["published_at"]) if a["published_at"] else None})
    for i in range(len(fps)):
        for j in range(i + 1, len(fps)):
            if _same_report(fps[i], fps[j]):
                uf.union(fps[i]["ref"], fps[j]["ref"])
    for p in posts:
        ref = f"s{p['id']}"
        uf.find(ref)
        for u in json.loads(p["linked_urls"] or "[]"):
            target = by_url.get(canonical_url(u)) if u.startswith("http") else None
            if target:
                uf.union(ref, target)
    groups: dict[str, list[str]] = {}
    for ref in uf.p:
        groups.setdefault(uf.find(ref), []).append(ref)
    # Keep event ids stable across re-runs: a group keeps the id most of its members had before,
    # so event_ids written into stories.json stay valid after `arappor period` is run again.
    previous = {r: eid for r, eid in conn.execute(
        "select ei.ref, ei.event_id from event_items ei join events e on e.id=ei.event_id where e.month=?", (month,))}
    old = sorted(set(previous.values()))
    conn.executemany("delete from event_items where event_id=?", [(i,) for i in old])
    conn.execute("delete from events where month=?", (month,))
    ordered = sorted((sorted(refs) for refs in groups.values()), key=lambda refs: (-len(refs), refs))
    taken: set[int] = set()
    fresh: list[list[str]] = []
    for refs in ordered:
        votes = Counter(previous[r] for r in refs if r in previous and previous[r] not in taken)
        if votes:
            eid = votes.most_common(1)[0][0]
            taken.add(eid)
            conn.execute("insert into events(id, month) values(?,?)", (eid, month))
            conn.executemany("insert into event_items(event_id, ref) values(?,?)", [(eid, r) for r in refs])
        else:
            fresh.append(refs)
    for refs in fresh:
        eid = conn.execute("insert into events(month) values(?)", (month,)).lastrowid
        conn.executemany("insert into event_items(event_id, ref) values(?,?)", [(eid, r) for r in refs])
    conn.commit()
    return len(groups)


def event_of(conn, ref: str) -> int | None:
    row = conn.execute("select event_id from event_items where ref=?", (ref,)).fetchone()
    return row[0] if row else None
