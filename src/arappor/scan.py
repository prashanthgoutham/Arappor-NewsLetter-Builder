"""Run connectors, store what they return, and keep per-source health honest."""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

import feedparser

from .config import Config, SourceConfig, redact
from .connectors import REGISTRY, Ctx
from .connectors import gnews
from .http import FetchError, PoliteClient
from .models import FetchResult, Item
from .normalize import IST, canonical_url, fingerprint, match_keywords, match_locations, parse_date

OVERLAP = timedelta(days=1)


@dataclass
class ScanOutcome:
    source_id: str
    status: str
    found: int
    new: int
    message: str


def now_ist() -> datetime:
    return datetime.now(IST).replace(microsecond=0)


def month_start(dt: datetime) -> datetime:
    return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def make_client() -> PoliteClient:
    return PoliteClient(min_interval={"news.google.com": 2.0, "api.gdeltproject.org": 5.5})


# ---------------------------------------------------------------- storing

def _relevance(item: Item, source: SourceConfig, cfg: Config) -> tuple[list[str], list[str], list[str], bool, bool]:
    text = f"{item.title} {item.description}"
    topics, terms, mentions = match_keywords(text, cfg.keywords)
    locations = match_locations(text, cfg.keywords)
    for t in item.raw.get("query_topics", []):
        if t not in topics:
            topics.append(t)
    mentions = mentions or bool(item.raw.get("query_arappor"))
    location_ok = bool(locations) or bool(source.params.get("regional")) or bool(item.raw.get("query_topics"))
    relevant = source.filter == "none" or mentions or (bool(topics) and location_ok)
    return topics, terms, locations, mentions, relevant


def _store_article(conn, item: Item, source: SourceConfig, cfg: Config, resolver, budget: list[int]) -> bool:
    now = now_ist().isoformat()
    alt = item.raw.get("google_url")
    if alt and conn.execute("select 1 from articles where alt_url=?", (alt,)).fetchone():
        return False
    url, status = item.url, item.raw.get("canonical_status", "resolved")
    if alt:
        if budget[0] > 0:
            budget[0] -= 1
            if conn.in_transaction:
                conn.commit()  # don't hold the write lock through a slow network decode
            url, status = resolver(alt)
        else:
            status = "unresolved"
    canon = canonical_url(url) if url.startswith("http") and status == "resolved" else url
    topics, terms, locations, mentions, relevant = _relevance(item, source, cfg)
    existing = conn.execute("select id, description, author, relevant from articles where canonical_url=?", (canon,)).fetchone()
    if existing:
        conn.execute(
            "update articles set description=coalesce(nullif(description,''),?), author=coalesce(nullif(author,''),?),"
            " relevant=max(relevant,?), mentions_arappor=max(mentions_arappor,?), alt_url=coalesce(alt_url,?) where id=?",
            (item.description, item.author, int(relevant), int(mentions), alt, existing["id"]))
        return False
    conn.execute(
        "insert into articles(source_id,url,canonical_url,canonical_status,title,publication,author,published_at,"
        "description,image_url,section,language,locations,matched_keywords,topics,mentions_arappor,relevant,"
        "fingerprint,via,retrieved_at,alt_url) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (source.id, url, canon, status, item.title, item.publication, item.author,
         item.published_at.isoformat() if item.published_at else None, item.description, item.image_url,
         item.raw.get("section", ""), item.language, ", ".join(locations), ", ".join(terms), ", ".join(topics),
         int(mentions), int(relevant), str(fingerprint(item.title)), item.via, now, alt))
    return True


def _store_social(conn, item: Item, source: SourceConfig) -> bool:
    if conn.execute("select 1 from social_posts where post_url=?", (item.url,)).fetchone():
        conn.execute("update social_posts set engagement=? where post_url=?", (json.dumps(item.engagement), item.url))
        return False
    official = item.raw.get("official", True)
    conn.execute(
        "insert into social_posts(source_id,platform,account,post_url,published_at,text,media_urls,linked_urls,"
        "engagement,via,retrieved_at) values(?,?,?,?,?,?,?,?,?,?,?)",
        (source.id, item.platform, item.account, item.url,
         item.published_at.isoformat() if item.published_at else None,
         (item.title + "\n\n" + item.description).strip() if item.description and item.description != item.title else item.title,
         item.image_url, json.dumps(item.linked_urls), json.dumps({**item.engagement, "official": official}),
         item.via, now_ist().isoformat()))
    return True


def store_items(conn, cfg: Config, source: SourceConfig, items: list[Item], resolver=None,
                budget: list[int] | None = None) -> int:
    resolver = resolver or gnews.resolve
    budget = budget if budget is not None else [300]
    new = 0
    for it in items:
        if it.kind == "social":
            new += _store_social(conn, it, source)
        else:
            new += _store_article(conn, it, source, cfg, resolver, budget)
    conn.commit()
    return new


# ---------------------------------------------------------------- scanning

def _sync_sources(conn, cfg: Config) -> None:
    for s in cfg.sources:
        conn.execute("insert into sources(id,kind,mechanism,name) values(?,?,?,?) "
                     "on conflict(id) do update set kind=excluded.kind, mechanism=excluded.mechanism, name=excluded.name",
                     (s.id, s.kind, s.mechanism, s.name))
    conn.commit()


def run_scan(cfg: Config, conn: sqlite3.Connection, client: PoliteClient, source_ids: list[str] | None = None,
             since: datetime | None = None, until: datetime | None = None, resolver=None,
             resolve_budget: int = 300, progress=None) -> list[ScanOutcome]:
    _sync_sources(conn, cfg)
    until = until or now_ist()
    budget = [resolve_budget]
    ctx = Ctx(client=client, config=cfg)
    outcomes: list[ScanOutcome] = []
    for src in cfg.sources:
        if not src.enabled or (source_ids and src.id not in source_ids):
            continue
        row = conn.execute("select last_success_at from sources where id=?", (src.id,)).fetchone()
        last = parse_date(row["last_success_at"]) if row and row["last_success_at"] else None
        s_since = since or ((last - OVERLAP) if last else month_start(until))
        started = now_ist().isoformat()
        if progress:
            progress(f"scanning {src.id} ({s_since.date()} -> {until.date()})")
        fn = REGISTRY.get(src.mechanism)
        try:
            res = fn(src, s_since, until, ctx) if fn else FetchResult(src.id, "failed", message=f"unknown mechanism {src.mechanism}")
        except Exception as e:  # one broken connector must not stop the others
            res = FetchResult(src.id, "failed", message=f"{type(e).__name__}: {e}")
        new = 0
        if res.status in ("ok", "partial"):
            new = store_items(conn, cfg, src, res.items, resolver, budget)
        msg = redact(res.message)
        new_success = None
        if res.status == "ok":
            new_success = until
        elif res.status == "partial":
            dates = [i.published_at for i in res.items if i.published_at]
            new_success = max(dates) if dates else None
        if new_success and (last is None or new_success > last):
            conn.execute("update sources set last_success_at=? where id=?", (new_success.isoformat(), src.id))
        conn.execute("update sources set status=?, last_checked_at=?, last_error=? where id=?",
                     (res.status, now_ist().isoformat(), None if res.status == "ok" else msg, src.id))
        conn.execute("insert into scan_runs(source_id,started_at,finished_at,status,found,new,message) values(?,?,?,?,?,?,?)",
                     (src.id, started, now_ist().isoformat(), res.status, len(res.items), new, msg))
        conn.commit()
        outcomes.append(ScanOutcome(src.id, res.status, len(res.items), new, msg))
    return outcomes


# ---------------------------------------------------------------- enrichment

def _meta(html: str, *names: str) -> str:
    for n in names:
        for pat in (rf'<meta[^>]+(?:property|name)=["\']{re.escape(n)}["\'][^>]*content=["\']([^"\']*)["\']',
                    rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(n)}["\']'):
            m = re.search(pat, html, re.I)
            if m and m.group(1).strip():
                return m.group(1).strip()
    return ""


def enrich(conn, cfg: Config, client: PoliteClient, limit: int = 200) -> int:
    """Fetch page metadata for relevant articles that lack a description or author. Never redistributes text."""
    fetchable = {s.id for s in cfg.sources if s.fetch_pages}
    rows = conn.execute(
        "select id, source_id, canonical_url from articles where relevant=1 and enriched_at is null "
        "and canonical_status='resolved' and canonical_url like 'http%' "
        "and (coalesce(description,'')='' or coalesce(author,'')='') order by published_at desc limit ?", (limit,)).fetchall()
    done = 0
    for r in rows:
        url = r["canonical_url"]
        host = url.split("/")[2].lower()
        skip = (r["source_id"] not in fetchable or any(host == d or host.endswith("." + d) for d in cfg.no_fetch_domains))
        if not skip and client.allowed(url):
            try:
                resp = client.get(url)
            except FetchError:
                resp = None
            if resp is not None and resp.status_code == 200:
                html = resp.text[:400_000]
                published = parse_date(_meta(html, "article:published_time"))
                conn.execute(
                    "update articles set description=coalesce(nullif(description,''),?), author=coalesce(nullif(author,''),?),"
                    " image_url=coalesce(nullif(image_url,''),?), published_at=coalesce(published_at,?) where id=?",
                    (_meta(html, "og:description", "description"), _meta(html, "author", "article:author"),
                     _meta(html, "og:image"), published.isoformat() if published else None, r["id"]))
                done += 1
        conn.execute("update articles set enriched_at=? where id=?", (now_ist().isoformat(), r["id"]))
        conn.commit()
    return done


# ---------------------------------------------------------------- health

def health(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "select s.id, s.name, s.mechanism, s.status, s.last_success_at, s.last_checked_at, s.last_error, "
        "(select found from scan_runs where source_id=s.id order by id desc limit 1) as last_found, "
        "(select new from scan_runs where source_id=s.id order by id desc limit 1) as last_new "
        "from sources s order by s.id")]


def verify_feeds(cfg: Config, client: PoliteClient) -> list[dict]:
    out = []
    for s in cfg.sources:
        if s.mechanism not in ("rss", "youtube_rss"):
            continue
        url = s.url or f"https://www.youtube.com/feeds/videos.xml?channel_id={s.params.get('channel_id', '')}"
        try:
            resp = client.get(url)
            n = len(feedparser.parse(resp.content).entries) if resp.status_code == 200 else 0
            status = "ok" if resp.status_code == 200 and n else ("empty" if resp.status_code == 200 else f"HTTP {resp.status_code}")
        except FetchError as e:
            n, status = 0, f"failed: {e}"
        out.append({"id": s.id, "url": url, "status": status, "items": n})
    return out
