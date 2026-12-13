"""SQLite storage. Every record keeps its source URL and retrieval time."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

SCHEMA = """
create table if not exists sources(
  id text primary key, kind text, mechanism text, name text,
  status text default 'never_run', last_success_at text, last_error text, last_checked_at text);

create table if not exists scan_runs(
  id integer primary key, source_id text, started_at text, finished_at text,
  status text, found integer, new integer, message text);

create table if not exists articles(
  id integer primary key, source_id text, url text, canonical_url text unique,
  canonical_status text default 'resolved', title text, publication text, author text,
  published_at text, description text, image_url text, section text, language text default 'en',
  locations text default '', matched_keywords text default '', topics text default '',
  mentions_arappor integer default 0, relevant integer default 0, fingerprint text,
  via text, retrieved_at text, alt_url text, enriched_at text);

create table if not exists social_posts(
  id integer primary key, source_id text, platform text, account text, post_url text unique,
  published_at text, text text, media_urls text default '', linked_urls text default '',
  engagement text default '{}', via text, retrieved_at text);

create table if not exists events(id integer primary key, month text);
create table if not exists event_items(event_id integer, ref text, primary key(event_id, ref));

create table if not exists stories(month text, id integer, title text, status text, summary text, primary key(month, id));
create table if not exists story_events(month text, story_id integer, event_id integer, primary key(month, story_id, event_id));
create table if not exists timeline(id integer primary key, month text, story_id integer, date text, stage text, text text, ref text);

create table if not exists images(
  id integer primary key, url text unique, local_file text, source text, permitted integer default 0,
  basis text, attribution text, alt text, caption text);

create table if not exists issues(
  month text, language text, status text default 'draft', selection_approved_at text,
  copy_approved_at text, approved_by text, json text, primary key(month, language));

create table if not exists selections(month text, section text, position integer, story_id integer);
create table if not exists selection_docs(month text primary key, json text, saved_at text);
create table if not exists citations(month text, language text, section text, ref text);

create index if not exists idx_articles_pub on articles(published_at);
create index if not exists idx_articles_alt on articles(alt_url);
create index if not exists idx_social_pub on social_posts(published_at);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout = 30000")
    try:
        conn.execute("pragma journal_mode = wal")  # lets Claude read while a scheduled scan writes
    except sqlite3.OperationalError:
        pass
    cols = {r[1] for r in conn.execute("pragma table_info(story_events)")}
    if cols and "month" not in cols:  # pre-release layout: stories are re-imported from stories.json
        conn.executescript("drop table story_events; drop table stories; drop table timeline;")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def ref_for(kind: str, item_id: int) -> str:
    return ("a" if kind == "article" else "s") + str(item_id)


_REF = re.compile(r"^([as])(\d+)$")


def resolve_ref(conn: sqlite3.Connection, ref: str) -> dict | None:
    """Return the stored record for a ref ("a12" article, "s5" social post), with a uniform 'url' key."""
    m = _REF.match(ref or "")
    if not m:
        return None
    kind, num = m.group(1), int(m.group(2))
    if kind == "a":
        row = conn.execute("select * from articles where id=?", (num,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["kind"] = "article"
        d["url"] = d.get("canonical_url") or d.get("url")
    else:
        row = conn.execute("select * from social_posts where id=?", (num,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["kind"] = "social"
        d["url"] = d["post_url"]
    d["ref"] = ref
    return d
