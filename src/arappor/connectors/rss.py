"""Publisher RSS / Atom feeds."""
from __future__ import annotations

import feedparser

from ..http import FetchError
from ..models import FetchResult, Item
from ..normalize import parse_date
from . import in_window, register, strip_html


def _image(entry) -> str:
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key) or []:
            if m.get("url", "").startswith("http"):
                return m["url"]
    for enc in entry.get("enclosures") or []:
        if (enc.get("type") or "").startswith("image") and enc.get("href"):
            return enc["href"]
    return ""


def parse_feed(content: bytes, source, since, until) -> list[Item]:
    feed = feedparser.parse(content)
    items: list[Item] = []
    for e in feed.entries:
        published = parse_date(e.get("published") or e.get("updated"))
        if not in_window(published, since, until):
            continue
        link = e.get("link") or ""
        if not link:
            continue
        items.append(Item(
            kind="article",
            source_id=source.id,
            url=link.strip(),
            title=strip_html(e.get("title", "")),
            published_at=published,
            description=strip_html(e.get("summary", ""))[:1000],
            author=strip_html(e.get("author", "")),
            publication=source.publication or feed.feed.get("title", ""),
            image_url=_image(e),
            language=source.params.get("lang", "en"),
            via="rss",
            raw={"section": ", ".join(t.get("term", "") for t in e.get("tags") or [])},
        ))
    return items


@register("rss")
def fetch(source, since, until, ctx) -> FetchResult:
    try:
        resp = ctx.client.get(source.url)
    except FetchError as e:
        return FetchResult(source.id, "failed", message=str(e))
    if resp.status_code >= 400:
        return FetchResult(source.id, "failed", message=f"HTTP {resp.status_code} from {source.url}")
    items = parse_feed(resp.content, source, since, until)
    dates = [d for d in (parse_date(e.get("published") or e.get("updated")) for e in feedparser.parse(resp.content).entries) if d]
    oldest = min(dates) if dates else None
    if oldest and oldest > since:
        return FetchResult(source.id, "partial", items, message=f"{len(items)} items in window; the feed only reaches back "
                                                               f"to {oldest.isoformat(timespec='minutes')}")
    return FetchResult(source.id, "ok", items, message=f"{len(items)} items in window")
