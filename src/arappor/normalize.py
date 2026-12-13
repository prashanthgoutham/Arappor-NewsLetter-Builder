"""URL canonicalisation, content fingerprints, keyword/location matching and date parsing."""
from __future__ import annotations

import email.utils
import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from dateutil import parser as dateparser

from .config import Keywords

IST = ZoneInfo("Asia/Kolkata")

_TRACKING = {"fbclid", "gclid", "ref", "amp", "ref_src", "s", "cmpid", "ito", "from"}


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING
    ]
    path = parts.path.rstrip("/") if parts.path not in ("", "/") else ""
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


_STOP = {
    "the", "a", "an", "of", "in", "on", "for", "to", "and", "or", "at", "by", "with", "from", "is", "are",
    "was", "were", "be", "as", "its", "it", "this", "that", "over", "after", "into", "says", "said",
}


def _tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text or "").lower()
    toks = re.findall(r"[\w஀-௿]+", text)
    return [t for t in toks if t not in _STOP]


def fingerprint(title: str) -> int:
    """64-bit SimHash of a title's normalised tokens."""
    v = [0] * 64
    for tok in _tokens(title):
        h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest(), "big")
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    out = 0
    for i in range(64):
        if v[i] > 0:
            out |= 1 << i
    return out


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


_TAMIL = re.compile(r"[஀-௿]")


def _matcher(term: str):
    term = unicodedata.normalize("NFC", term)
    if _TAMIL.search(term):
        return lambda text: term in text
    flags = 0 if (term.isupper() and len(term) <= 6) else re.IGNORECASE
    rx = re.compile(r"(?<![\w])" + re.escape(term) + r"(?![\w])", flags)
    return lambda text: rx.search(text) is not None


_CACHE: dict[str, object] = {}


def _hit(term: str, text: str) -> bool:
    m = _CACHE.get(term)
    if m is None:
        m = _CACHE[term] = _matcher(term)
    return m(text)


def match_keywords(text: str, kw: Keywords) -> tuple[list[str], list[str], bool]:
    text = unicodedata.normalize("NFC", text or "")
    topics: list[str] = []
    terms: list[str] = []
    for topic, words in kw.topics.items():
        hits = [w for w in words if _hit(w, text)]
        if hits:
            topics.append(topic)
            terms.extend(hits)
    mentions = any(_hit(n, text) for n in kw.arappor_names)
    return topics, terms, mentions


def match_locations(text: str, kw: Keywords) -> list[str]:
    text = unicodedata.normalize("NFC", text or "")
    out: list[str] = []
    for loc in kw.locations:
        if loc not in out and _hit(loc, text):
            out.append(loc)
    return out


_GDELT = re.compile(r"^(\d{8})T(\d{6})Z$")


def parse_date(value) -> datetime | None:
    """Parse feed/API dates into an aware Asia/Kolkata datetime. Naive values are taken as IST."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip()
        m = _GDELT.match(s)
        try:
            if m:
                dt = datetime.strptime(m.group(1) + m.group(2) + "+0000", "%Y%m%d%H%M%S%z")
            else:
                try:
                    dt = email.utils.parsedate_to_datetime(s)
                    if dt.tzinfo is None and re.search(r"-0000\s*$", s):
                        dt = dt.replace(tzinfo=timezone.utc)  # RFC 5322 "-0000" = UTC
                except (TypeError, ValueError, IndexError):
                    dt = dateparser.parse(s)
        except (ValueError, OverflowError, TypeError):
            return None
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(IST)
