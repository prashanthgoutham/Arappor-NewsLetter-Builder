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


def search_windows(since, until, run, cap: int, min_days: float = 2):
    """Run a date-ranged search; when it returns `cap` results (the service's maximum), split the window in half
    and search each half, down to `min_days`. Returns how many windows were still at the cap at that size."""
    still_capped = 0
    stack = [(since, until)]
    while stack:
        s, u = stack.pop()
        n = run(s, u)
        if n >= cap:
            if (u - s).total_seconds() >= min_days * 86400:
                mid = s + (u - s) / 2
                stack += [(mid, u), (s, mid)]
            else:
                still_capped += 1
    return still_capped


from . import rss, gnews, gdelt, youtube, meta, notes, last30days  # noqa: E402,F401  (registration side effects)
