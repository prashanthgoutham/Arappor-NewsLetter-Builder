"""Google News RSS search, per publisher domain, built from the keyword dictionary.

Google News links are redirect URLs (news.google.com/rss/articles/...). They are kept in raw["google_url"]
and resolved to the publisher's canonical URL at store time (see resolve()), within a per-scan budget.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote_plus

import feedparser
from googlenewsdecoder import gnewsdecoder

from ..config import Keywords
from ..http import FetchError
from ..models import FetchResult, Item
from ..normalize import parse_date
from . import in_window, register, search_windows, strip_html

MAX_TERMS = 8
RESULT_CAP = 100  # Google News RSS returns at most 100 entries per search
_TAMIL = re.compile(r"[஀-௿]")
LOCATIONS = {
    "en": ["Chennai", "Tamil Nadu", "Tambaram"],
    "ta": ["சென்னை", "தமிழ்நாடு", "தமிழக"],
}


@dataclass
class Query:
    text: str
    topic: str | None = None
    arappor: bool = False
    base: str = ""  # the search without its date range

    def dated(self, since, until) -> str:
        return (self.base or self.text) + _dates(since, until)


def _dates(since, until) -> str:
    # before: is exclusive, so the last day is included; split windows overlap by a day (duplicates are merged)
    return f" after:{since.date().isoformat()} before:{(until + timedelta(days=1)).date().isoformat()}"


def _q(term: str) -> str:
    return f'"{term}"' if " " in term else term


def _script_ok(term: str, lang: str) -> bool:
    return bool(_TAMIL.search(term)) == (lang == "ta")


def build_queries(domains, kw: Keywords, since, until, lang: str, arappor_only: bool = False) -> list[Query]:
    if len(domains) == 1:
        site = f"site:{domains[0]} "
    elif domains:
        site = "(" + " OR ".join(f"site:{d}" for d in domains) + ") "
    else:
        site = ""
    dates = _dates(since, until)
    out: list[Query] = []
    names = [n for n in kw.arappor_names if _script_ok(n, lang)] or kw.arappor_names
    base = site + "(" + " OR ".join(_q(n) for n in names) + ")"
    out.append(Query(base + dates, arappor=True, base=base))
    if arappor_only:
        return out
    loc = "(" + " OR ".join(_q(l) for l in LOCATIONS[lang]) + ")"
    for topic, terms in kw.topics.items():
        terms = [t for t in terms if _script_ok(t, lang)]
        for i in range(0, len(terms), MAX_TERMS):
            chunk = terms[i:i + MAX_TERMS]
            base = site + "(" + " OR ".join(_q(t) for t in chunk) + ") " + loc
            out.append(Query(base + dates, topic=topic, base=base))
    return out


def search_url(query: str, lang: str) -> str:
    params = "hl=ta&gl=IN&ceid=IN:ta" if lang == "ta" else "hl=en-IN&gl=IN&ceid=IN:en"
    return f"https://news.google.com/rss/search?q={quote_plus(query)}&{params}"


def resolve(google_url: str) -> tuple[str, str]:
    """Decode a Google News article URL to the publisher URL. Never raises."""
    try:
        r = gnewsdecoder(google_url, interval=1)
        if isinstance(r, dict) and r.get("success") and r.get("decoded_url"):
            return r["decoded_url"], "resolved"
    except Exception:  # decoder depends on Google internals; any failure keeps the Google link
        pass
    return google_url, "unresolved"


def resolver_for(client):
    """resolve(), paced by the client's Google News rate limit (the decoder makes its own requests)."""
    def resolve_paced(google_url: str) -> tuple[str, str]:
        client.wait("news.google.com")
        return resolve(google_url)
    return resolve_paced


@register("gnews")
def fetch(source, since, until, ctx) -> FetchResult:
    lang = source.params.get("lang", "en")
    queries = build_queries(source.params.get("domains", []), ctx.config.keywords, since, until, lang,
                            arappor_only=source.params.get("arappor_only", False))
    items: dict[str, Item] = {}
    failures = 0
    capped = 0

    def run(q, s, u) -> int:
        nonlocal failures
        try:
            resp = ctx.client.get(search_url(q.dated(s, u), lang))
        except FetchError:
            failures += 1
            return 0
        if resp.status_code >= 400:
            failures += 1
            return 0
        entries = feedparser.parse(resp.content).entries
        _collect(q, entries)
        return len(entries)

    def _collect(q, entries):
        for e in entries:
            published = parse_date(e.get("published"))
            if not in_window(published, since, until):
                continue
            gurl = e.get("link", "")
            src = e.get("source") or {}
            publication = src.get("title", "")
            title = strip_html(e.get("title", ""))
            if publication and title.endswith(" - " + publication):
                title = title[: -len(publication) - 3]
            it = items.get(gurl)
            if it is None:
                it = items[gurl] = Item(
                    kind="article", source_id=source.id, url=gurl, title=title, published_at=published,
                    publication=publication, language=lang, via="gnews",
                    raw={"google_url": gurl, "publisher_home": src.get("href", ""),
                         "query_topics": [], "query_arappor": False, "canonical_status": "pending"},
                )
            if q.topic and q.topic not in it.raw["query_topics"]:
                it.raw["query_topics"].append(q.topic)
            it.raw["query_arappor"] = it.raw["query_arappor"] or q.arappor

    for q in queries:
        capped += search_windows(since, until, lambda s, u, q=q: run(q, s, u), RESULT_CAP)
    if failures and not items and failures >= len(queries):
        return FetchResult(source.id, "failed", message=f"all {failures} Google News queries failed")
    status = "partial" if (failures or capped) else "ok"
    msg = f"{len(items)} items from {len(queries)} queries" + (f", {failures} queries failed" if failures else "")
    if capped:
        msg += f"; {capped} searches still hit the {RESULT_CAP}-result cap for a single day, so some results may be missing"
    return FetchResult(source.id, status, list(items.values()), message=msg)
