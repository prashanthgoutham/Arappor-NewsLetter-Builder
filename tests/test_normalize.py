import unicodedata
from datetime import datetime

from arappor.config import Keywords
from arappor.normalize import canonical_url, fingerprint, hamming, match_keywords, match_locations, parse_date

KW = Keywords(
    topics={"rti": ["RTI", "Right to Information"], "water": ["sewage", "கழிவுநீர்"]},
    locations=["Chennai", "Tamil Nadu", "சென்னை"],
    arappor_names=["Arappor", "அறப்போர்"],
)


def test_canonical_strips_tracking():
    assert canonical_url("https://WWW.X.com/a/?utm_source=t&id=2#c") == "https://www.x.com/a?id=2"
    assert canonical_url("https://x.com/a/b/?fbclid=1&amp=1") == "https://x.com/a/b"


def test_fingerprint_same_for_punctuation_variants():
    a = fingerprint("Arappor flags corruption risk in new tender rules!")
    b = fingerprint("Arappor flags corruption risk in new tender rules")
    assert hamming(a, b) == 0
    c = fingerprint("Tiger escapes from Vandalur zoo on outskirts of Chennai")
    assert hamming(a, c) > 10


def test_fingerprint_tamil_nfc():
    composed = "அறப்போர் இயக்கம் புகார்"
    decomposed = unicodedata.normalize("NFD", composed)
    assert fingerprint(composed) == fingerprint(decomposed)


def test_match_keywords_tamil_no_word_boundary():
    topics, terms, arappor = match_keywords("சென்னையில் அறப்போர் இயக்கம் கழிவுநீர் பிரச்சினை குறித்து புகார்", KW)
    assert arappor is True
    assert "water" in topics


def test_match_keywords_latin_word_boundary():
    assert "rti" in match_keywords("RTI reply shows delay", KW)[0]
    assert match_keywords("PARTIES clash over seats", KW)[0] == []
    assert match_keywords("hearty welcome", KW)[0] == []


def test_match_locations():
    assert match_locations("Floods in Chennai and across Tamil Nadu", KW) == ["Chennai", "Tamil Nadu"]
    assert match_locations("சென்னையில் மழை", KW) == ["சென்னை"]


def test_parse_date_rfc822_ist():
    d = parse_date("Sun, 13 Dec 2026 23:17:21 +0530")
    assert d.isoformat() == "2026-12-13T23:17:21+05:30"


def test_parse_date_gmt_converted_to_ist():
    assert parse_date("Sun, 30 Nov 2026 19:00:00 GMT").isoformat() == "2026-12-01T00:30:00+05:30"


def test_parse_date_minus_zero_is_utc():
    # RFC 5322: "-0000" means UTC with unknown local zone, not "no zone"
    assert parse_date("Sun, 30 Nov 2026 19:00:00 -0000").isoformat() == "2026-12-01T00:30:00+05:30"


def test_parse_date_gdelt():
    assert parse_date("20261127T143000Z").isoformat() == "2026-11-27T20:00:00+05:30"


def test_parse_date_naive_is_ist_and_bad_is_none():
    assert parse_date("2026-11-05 10:00").isoformat() == "2026-11-05T10:00:00+05:30"
    assert parse_date("not a date") is None
    assert parse_date(None) is None
    assert isinstance(parse_date(datetime(2026, 1, 1)), datetime)
