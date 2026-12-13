"""Independent source connectors. Each one: fetch(source, since, until, ctx) -> FetchResult."""
from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape
from typing import Callable

from ..config import Config
from ..http import PoliteClient


@dataclass
class Ctx:
    client: PoliteClient
    config: Config


REGISTRY: dict[str, Callable] = {}


def register(mechanism: str):
    def deco(fn):
        REGISTRY[mechanism] = fn
        return fn
    return deco


_TAG = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", unescape(_TAG.sub(" ", text or ""))).strip()


def in_window(dt, since, until) -> bool:
    return dt is not None and since <= dt < until


from . import rss, gnews, gdelt, youtube, meta, notes, last30days  # noqa: E402,F401  (registration side effects)
