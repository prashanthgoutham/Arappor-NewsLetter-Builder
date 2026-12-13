"""Reporting periods, the Claude hand-off export, story import and the month-in-numbers counts."""
from __future__ import annotations

from datetime import datetime

from .normalize import IST


def period_bounds(month: str) -> tuple[datetime, datetime]:
    """Half-open [start, end) of a calendar month in Asia/Kolkata."""
    y, m = map(int, month.split("-"))
    start = datetime(y, m, 1, tzinfo=IST)
    end = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1, tzinfo=IST)
    return start, end
