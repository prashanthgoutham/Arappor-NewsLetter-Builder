"""Manual activity log kept by Arappor staff: notes/YYYY-MM.md

Each list line:  - YYYY-MM-DD | title | url-or-document-reference | optional description
A line without a web link (e.g. "doc: WP 1234/2026") is stored as arappor-record:<reference>.
"""
from __future__ import annotations

from datetime import date, datetime

from ..models import FetchResult, Item
from ..normalize import IST
from . import in_window, register


def _months(since, until):
    y, m = since.year, since.month
    while (y, m) <= (until.year, until.month):
        yield f"{y:04d}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


@register("notes")
def fetch(source, since, until, ctx) -> FetchResult:
    folder = ctx.config.root / "notes"
    items: list[Item] = []
    bad: list[str] = []
    for month in _months(since, until):
        path = folder / f"{month}.md"
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line.startswith("- "):
                continue
            parts = [p.strip() for p in line[2:].split("|")]
            try:
                d = date.fromisoformat(parts[0])
                title, ref = parts[1], parts[2]
                if not title or not ref:
                    raise ValueError
            except (ValueError, IndexError):
                bad.append(f"{path.name}: {line[2:60]}")
                continue
            published = datetime(d.year, d.month, d.day, 12, 0, tzinfo=IST)
            if not in_window(published, since, until):
                continue
            url = ref if ref.startswith(("http://", "https://")) else "arappor-record:" + ref.removeprefix("doc:").strip()
            items.append(Item(kind="article", source_id=source.id, url=url, title=title, published_at=published,
                              description=parts[3] if len(parts) > 3 else "", publication="Arappor record",
                              language="ta" if any("஀" <= ch <= "௿" for ch in title) else "en", via="notes"))
    if bad:
        return FetchResult(source.id, "partial", items, message=f"{len(items)} entries; skipped malformed: " + "; ".join(bad))
    return FetchResult(source.id, "ok", items, message=f"{len(items)} entries")
