"""GDELT DOC 2.0 API: a backup sweep across Indian outlets. Hard limit: one request per 5 seconds."""
from __future__ import annotations

import json
import re
from datetime import timezone
from urllib.parse import quote

from ..http import FetchError
from ..models import FetchResult, Item
from ..normalize import parse_date
from . import in_window, register, search_windows

HOST = "api.gdeltproject.org"
INTERVAL = 5.5
MAX_TERMS = 6
RESULT_CAP = 250  # maxrecords ceiling of the DOC API
_TAMIL = re.compile(r"[஀-௿]")


def _q(t: str) -> str:
    return f'"{t}"' if " " in t else t


def build_queries(kw, params) -> list[tuple[str, str | None, bool]]:
    tail = f" sourcecountry:{params.get('sourcecountry', 'IN')}"
    if params.get("domain"):
        tail += f" domainis:{params['domain']}"
    names = [n for n in kw.arappor_names if not _TAMIL.search(n)]
    out = [("(" + " OR ".join(_q(n) for n in names) + ")" + tail, None, True)]
    for topic, terms in kw.topics.items():
        terms = [t for t in terms if not _TAMIL.search(t) and len(t) > 2]
        for i in range(0, len(terms), MAX_TERMS):
            chunk = terms[i:i + MAX_TERMS]
            out.append(("(" + " OR ".join(_q(t) for t in chunk) + ') (Chennai OR "Tamil Nadu")' + tail, topic, False))
    return out


def _stamp(dt) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


@register("gdelt")
def fetch(source, since, until, ctx) -> FetchResult:
    ctx.client.min_interval[HOST] = INTERVAL
    queries = build_queries(ctx.config.keywords, source.params)
    items: dict[str, Item] = {}
    problems: list[str] = []
    capped = 0
    attempts = 0

    def run(text, topic, arappor, s, u) -> int:
        nonlocal attempts
        attempts += 1
        url = (f"https://{HOST}/api/v2/doc/doc?query={quote(text)}&mode=artlist&format=json&maxrecords={RESULT_CAP}"
               f"&startdatetime={_stamp(s)}&enddatetime={_stamp(u)}")
        try:
            resp = ctx.client.get(url)
            data = json.loads(resp.text) if resp.status_code == 200 else None
        except FetchError as e:
            problems.append(str(e))
            return 0
        except json.JSONDecodeError:
            problems.append(f"non-JSON reply: {resp.text[:80]}")
            return 0
        if data is None:
            problems.append(f"HTTP {resp.status_code}")
            return 0
        arts = data.get("articles", [])
        _collect(arts, topic, arappor)
        return len(arts)

    def _collect(arts, topic, arappor):
        for a in arts:
            published = parse_date(a.get("seendate"))
            if not in_window(published, since, until) or not a.get("url"):
                continue
            it = items.get(a["url"])
            if it is None:
                it = items[a["url"]] = Item(
                    kind="article", source_id=source.id, url=a["url"], title=a.get("title", "").strip(),
                    published_at=published, publication=a.get("domain", ""), image_url=a.get("socialimage", ""),
                    language="en" if a.get("language") == "English" else (a.get("language") or "").lower()[:2],
                    via="gdelt", raw={"query_topics": [], "query_arappor": False},
                )
            if topic and topic not in it.raw["query_topics"]:
                it.raw["query_topics"].append(topic)
            it.raw["query_arappor"] = it.raw["query_arappor"] or arappor
            # GDELT sees the domain, not the brand name

    for text, topic, arappor in queries:
        capped += search_windows(since, until, lambda s, u, t=text, tp=topic, ar=arappor: run(t, tp, ar, s, u),
                                 RESULT_CAP, min_days=1)
    if problems and len(problems) == attempts and not items:
        return FetchResult(source.id, "failed", message="; ".join(problems[:3]))
    status = "partial" if (problems or capped) else "ok"
    msg = f"{len(items)} items from {len(queries)} queries"
    if problems:
        msg += f"; {len(problems)} queries failed ({problems[0]})"
    if capped:
        msg += f"; {capped} searches still hit the {RESULT_CAP}-result cap for a single day, so some results may be missing"
    return FetchResult(source.id, status, list(items.values()), message=msg)
