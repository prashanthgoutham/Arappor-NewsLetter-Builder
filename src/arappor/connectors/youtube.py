"""YouTube channel uploads via the free channel RSS feed (latest 15 videos; keyless)."""
from __future__ import annotations

import re

import feedparser

from ..http import FetchError
from ..models import FetchResult, Item
from ..normalize import parse_date
from . import in_window, register, strip_html

_TAMIL = re.compile(r"[஀-௿]")


@register("youtube_rss")
def fetch(source, since, until, ctx) -> FetchResult:
    cid = source.params.get("channel_id")
    if not cid:
        return FetchResult(source.id, "unavailable", message="channel_id not set in sources.yaml")
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = ctx.client.get(url)
    except FetchError as e:
        return FetchResult(source.id, "failed", message=str(e))
    if resp.status_code >= 400:
        return FetchResult(source.id, "failed", message=f"HTTP {resp.status_code}")
    feed = feedparser.parse(resp.content)
    items: list[Item] = []
    oldest = None
    for e in feed.entries:
        published = parse_date(e.get("published"))
        if published and (oldest is None or published < oldest):
            oldest = published
        if not in_window(published, since, until):
            continue
        vid = e.get("yt_videoid", "")
        thumb = ""
        for t in e.get("media_thumbnail") or []:
            thumb = t.get("url", "")
        title = strip_html(e.get("title", ""))
        desc = strip_html((e.get("media_group") or {}).get("media_description", "") if isinstance(e.get("media_group"), dict) else e.get("summary", ""))
        items.append(Item(
            kind="social", source_id=source.id, url=e.get("link", f"https://www.youtube.com/watch?v={vid}"),
            title=title, published_at=published, description=desc[:1500], platform="youtube",
            account=source.account, image_url=thumb or (f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else ""),
            engagement={"views": int(e["media_statistics"]["views"])} if e.get("media_statistics", {}).get("views") else {},
            language="ta" if _TAMIL.search(title) else "en", via="youtube_rss", raw={"video_id": vid},
        ))
    status, msg = "ok", f"{len(items)} videos in window"
    if oldest and oldest > since and len(feed.entries) >= 15:
        status = "partial"
        msg += f"; the feed only reaches back to {oldest.date().isoformat()} (latest 15 videos)"
    return FetchResult(source.id, status, items, message=msg)
