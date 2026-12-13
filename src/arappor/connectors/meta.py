"""Facebook Page and Instagram posts via the official Meta Graph API.

Needs a Page access token from an admin of facebook.com/Arappor (META_PAGE_TOKEN, META_PAGE_ID) and,
for Instagram, the linked professional account id (META_IG_USER_ID). Without them the source is
reported 'unavailable' — never as scanned.
"""
from __future__ import annotations

import re

from ..config import redact, secret
from ..http import FetchError
from ..models import FetchResult, Item
from ..normalize import parse_date
from . import in_window, register

GRAPH = "https://graph.facebook.com/v21.0"
_URL = re.compile(r"https?://[^\s)>\]]+")


def _pages(ctx, url: str, until_n: int = 20):
    for _ in range(until_n):
        resp = ctx.client.get(url)
        data = resp.json()
        if resp.status_code >= 400 or "error" in data:
            msg = (data.get("error") or {}).get("message", f"HTTP {resp.status_code}")
            raise FetchError(msg)
        yield from data.get("data", [])
        url = (data.get("paging") or {}).get("next")
        if not url:
            return


def _run(source, since, until, ctx, url, mapper) -> FetchResult:
    items: list[Item] = []
    try:
        for row in _pages(ctx, url):
            it = mapper(row)
            if it and in_window(it.published_at, since, until):
                items.append(it)
            elif it and it.published_at and it.published_at < since:
                break
    except (FetchError, ValueError) as e:
        status = "partial" if items else "failed"
        return FetchResult(source.id, status, items, message=redact(f"Graph API error: {e}"))
    return FetchResult(source.id, "ok", items, message=f"{len(items)} posts in window")


@register("meta_facebook")
def fetch_facebook(source, since, until, ctx) -> FetchResult:
    token, page = secret("META_PAGE_TOKEN"), secret("META_PAGE_ID")
    if not token or not page:
        missing = "META_PAGE_TOKEN" if not token else "META_PAGE_ID"
        return FetchResult(source.id, "unavailable",
                           message=f"{missing} not set — needs a Page access token from an admin of facebook.com/Arappor (see .env.example)")
    url = (f"{GRAPH}/{page}/posts?fields=message,created_time,permalink_url,full_picture"
           f"&since={int(since.timestamp())}&until={int(until.timestamp())}&limit=100&access_token={token}")

    def mapper(row):
        text = row.get("message", "")
        return Item(kind="social", source_id=source.id, url=row.get("permalink_url", ""), title=text[:140],
                    published_at=parse_date(row.get("created_time")), description=text, platform="facebook",
                    account=source.account, image_url=row.get("full_picture", ""), linked_urls=_URL.findall(text),
                    via="meta", language="ta" if re.search(r"[஀-௿]", text) else "en")

    return _run(source, since, until, ctx, url, mapper)


@register("meta_instagram")
def fetch_instagram(source, since, until, ctx) -> FetchResult:
    token, user = secret("META_PAGE_TOKEN"), secret("META_IG_USER_ID")
    if not token or not user:
        missing = "META_PAGE_TOKEN" if not token else "META_IG_USER_ID"
        return FetchResult(source.id, "unavailable",
                           message=f"{missing} not set — needs the Instagram professional account linked to Arappor's Page (see .env.example)")
    url = (f"{GRAPH}/{user}/media?fields=caption,timestamp,permalink,media_url,thumbnail_url,media_type"
           f"&limit=100&access_token={token}")

    def mapper(row):
        text = row.get("caption", "")
        img = row.get("thumbnail_url") if row.get("media_type") == "VIDEO" else row.get("media_url")
        return Item(kind="social", source_id=source.id, url=row.get("permalink", ""), title=text[:140],
                    published_at=parse_date(row.get("timestamp")), description=text, platform="instagram",
                    account=source.account, image_url=img or "", linked_urls=_URL.findall(text), via="meta",
                    language="ta" if re.search(r"[஀-௿]", text) else "en")

    return _run(source, since, until, ctx, url, mapper)
