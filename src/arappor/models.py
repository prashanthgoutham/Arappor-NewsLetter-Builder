"""Normalised records passed between connectors, the store and the renderer."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

Status = Literal["ok", "partial", "failed", "unavailable"]


@dataclass
class Item:
    kind: Literal["article", "social"]
    source_id: str
    url: str
    title: str
    published_at: datetime | None = None
    description: str = ""
    author: str = ""
    publication: str = ""
    platform: str = ""
    account: str = ""
    image_url: str = ""
    linked_urls: list[str] = field(default_factory=list)
    engagement: dict = field(default_factory=dict)
    language: str = "en"
    via: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class FetchResult:
    source_id: str
    status: Status
    items: list[Item] = field(default_factory=list)
    message: str = ""
