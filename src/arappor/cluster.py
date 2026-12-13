"""Group a month's items into events: duplicates, syndicated copies and posts linking to the same article.

The script only proposes events. Claude decides which events form a story, and says why.
"""
from __future__ import annotations

import json

from .normalize import canonical_url, hamming
from .period import period_bounds

MAX_HAMMING = 10  # title SimHash distance treated as the same report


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
    arts = conn.execute("select id, url, canonical_url, fingerprint from articles where relevant=1 "
                        "and published_at>=? and published_at<?", (s, e)).fetchall()
    posts = conn.execute("select id, linked_urls from social_posts where published_at>=? and published_at<?", (s, e)).fetchall()
    uf = _UF()
    by_url: dict[str, str] = {}
    fps: list[tuple[str, int]] = []
    for a in arts:
        ref = f"a{a['id']}"
        uf.find(ref)
        for u in {a["canonical_url"], canonical_url(a["url"]) if (a["url"] or "").startswith("http") else a["url"]}:
            if u:
                if u in by_url:
                    uf.union(ref, by_url[u])
                by_url[u] = ref
        if a["fingerprint"]:
            fps.append((ref, int(a["fingerprint"])))
    for i in range(len(fps)):
        ri, fi = fps[i]
        for j in range(i + 1, len(fps)):
            if hamming(fi, fps[j][1]) <= MAX_HAMMING:
                uf.union(ri, fps[j][0])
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
    old = [r[0] for r in conn.execute("select id from events where month=?", (month,))]
    conn.executemany("delete from event_items where event_id=?", [(i,) for i in old])
    conn.execute("delete from events where month=?", (month,))
    for refs in groups.values():
        eid = conn.execute("insert into events(month) values(?)", (month,)).lastrowid
        conn.executemany("insert into event_items(event_id, ref) values(?,?)", [(eid, r) for r in sorted(refs)])
    conn.commit()
    return len(groups)


def event_of(conn, ref: str) -> int | None:
    row = conn.execute("select event_id from event_items where ref=?", (ref,)).fetchone()
    return row[0] if row else None
