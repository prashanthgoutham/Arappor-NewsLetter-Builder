import json

import pytest

from arappor import cluster, period
from arappor.normalize import parse_date

from .helpers import add_article, add_post


def test_period_bounds_ist_edges():
    start, end = period.period_bounds("2026-11")
    assert start.isoformat() == "2026-11-01T00:00:00+05:30" and end.isoformat() == "2026-12-01T00:00:00+05:30"
    assert start <= parse_date("2026-11-30T23:30:00+05:30") < end
    assert not parse_date("2026-12-01T00:10:00+05:30") < end
    assert not parse_date("Sun, 30 Nov 2026 19:00:00 GMT") < end  # = 1 Dec 00:30 IST
    assert period.period_bounds("2026-12")[1].isoformat() == "2027-01-01T00:00:00+05:30"


def test_items_in_period_respects_ist_boundary(conn):
    add_article(conn, "Late November story", "https://a.in/late", "2026-11-30T23:30:00+05:30")
    add_article(conn, "Early December story", "https://a.in/early", "2026-12-01T00:10:00+05:30")
    refs = [i["title"] for i in period.period_items(conn, "2026-11")]
    assert refs == ["Late November story"]


def test_events_join_syndicated_titles(conn):
    a = add_article(conn, "DVAC files chargesheet against former minister in Rs 98 crore graft case", "https://a.in/1", "2026-11-05T10:00:00+05:30")
    b = add_article(conn, "DVAC files chargesheet against former minister in Rs 98 crore graft case!", "https://b.in/1", "2026-11-05T12:00:00+05:30", publication="DT Next")
    cluster.build_events(conn, "2026-11")
    assert cluster.event_of(conn, a) == cluster.event_of(conn, b)


def test_events_join_social_link(conn):
    a = add_article(conn, "Arappor flags corruption risk in tender rules", "https://toi.in/x", "2026-11-05T10:00:00+05:30", mentions=1)
    s = add_post(conn, "Our report in TOI today https://toi.in/x", "https://x.com/Arappor/status/1", "2026-11-05T12:00:00+05:30",
                 linked=["https://toi.in/x?utm_source=twitter"])
    cluster.build_events(conn, "2026-11")
    assert cluster.event_of(conn, a) == cluster.event_of(conn, s)


def test_events_do_not_join_unrelated(conn):
    a = add_article(conn, "Sewage overflow in Velachery", "https://a.in/2", "2026-11-05T10:00:00+05:30")
    b = add_article(conn, "Tiger escapes from Vandalur zoo", "https://a.in/3", "2026-11-06T10:00:00+05:30")
    n = cluster.build_events(conn, "2026-11")
    assert n == 2 and cluster.event_of(conn, a) != cluster.event_of(conn, b)


def test_build_events_is_repeatable(conn):
    add_article(conn, "Sewage overflow in Velachery", "https://a.in/2", "2026-11-05T10:00:00+05:30")
    assert cluster.build_events(conn, "2026-11") == cluster.build_events(conn, "2026-11") == 1
    assert conn.execute("select count(*) from events").fetchone()[0] == 1


def test_export_period_puts_arappor_first(conn, tmp_path):
    add_article(conn, "Sewage overflow in Velachery", "https://a.in/2", "2026-11-02T10:00:00+05:30")
    add_article(conn, "Arappor complaint on STP tender", "https://a.in/9", "2026-11-20T10:00:00+05:30", mentions=1)
    add_article(conn, "Not relevant", "https://a.in/0", "2026-11-03T10:00:00+05:30", relevant=0)
    add_post(conn, "Press meet today", "https://x.com/Arappor/status/7", "2026-11-25T10:00:00+05:30")
    cluster.build_events(conn, "2026-11")
    out = period.export_period(conn, "2026-11", tmp_path / "period.json")
    data = json.loads(out.read_text(encoding="utf-8"))
    titles = [i["title"] for i in data["items"]]
    assert "Not relevant" not in titles
    assert titles[0] in ("Arappor complaint on STP tender", "Press meet today")
    assert {i["ref"][0] for i in data["items"]} == {"a", "s"}
    assert all("event_id" in i for i in data["items"])


def _stories(path, refs, event_ids):
    path.write_text(json.dumps([{
        "id": 1, "title": "STP tender", "status": "under_investigation", "summary": "s", "event_ids": event_ids,
        "timeline": [{"date": "2026-11-04", "stage": "investigation", "text": "Arappor complaint", "ref": refs[0]},
                     {"date": "2026-11-10", "stage": "govt_response", "text": "Board replied", "ref": refs[1]},
                     {"date": "2026-11-20", "stage": "court", "text": "HC hearing", "ref": refs[1]},
                     {"date": "2026-10-01", "stage": "govt_response", "text": "earlier reply (background)", "ref": refs[1]}]}]),
        encoding="utf-8")


def test_import_stories_rejects_unknown_ref(conn, tmp_path):
    a = add_article(conn, "Arappor complaint", "https://a.in/9", "2026-11-04T10:00:00+05:30", mentions=1)
    cluster.build_events(conn, "2026-11")
    p = tmp_path / "stories.json"
    _stories(p, [a, "a999"], [])
    with pytest.raises(ValueError, match="a999"):
        period.import_stories(conn, "2026-11", p)
    _stories(p, [a, a], [12345])
    with pytest.raises(ValueError, match="12345"):
        period.import_stories(conn, "2026-11", p)


def test_import_stories_replaces_month(conn, tmp_path):
    a = add_article(conn, "Arappor complaint", "https://a.in/9", "2026-11-04T10:00:00+05:30", mentions=1)
    cluster.build_events(conn, "2026-11")
    ev = cluster.event_of(conn, a)
    p = tmp_path / "stories.json"
    _stories(p, [a, a], [ev])
    assert period.import_stories(conn, "2026-11", p) == 1
    assert period.import_stories(conn, "2026-11", p) == 1
    assert conn.execute("select count(*) from stories").fetchone()[0] == 1
    assert conn.execute("select count(*) from timeline").fetchone()[0] == 4


def test_month_numbers_from_records(conn, tmp_path):
    a = add_article(conn, "Arappor complaint", "https://a.in/9", "2026-11-04T10:00:00+05:30", mentions=1)
    add_article(conn, "Other relevant", "https://a.in/8", "2026-11-05T10:00:00+05:30")
    add_article(conn, "Irrelevant", "https://a.in/7", "2026-11-05T10:00:00+05:30", relevant=0)
    add_article(conn, "December", "https://a.in/6", "2026-12-02T10:00:00+05:30")
    add_post(conn, "post 1", "https://x.com/Arappor/status/1", "2026-11-05T10:00:00+05:30")
    add_post(conn, "post 2", "https://x.com/Arappor/status/2", "2026-11-06T10:00:00+05:30")
    cluster.build_events(conn, "2026-11")
    p = tmp_path / "stories.json"
    _stories(p, [a, a], [])
    period.import_stories(conn, "2026-11", p)
    conn.execute("insert into selections(month,section,position,story_id) values('2026-11','major',0,1)")
    nums = period.month_numbers(conn, "2026-11")
    assert nums == {"social_posts": 2, "articles": 2, "stories": 1, "govt_responses": 1,
                    "court_developments": 1, "ongoing": 1}


def test_event_ids_stay_the_same_when_a_month_is_re_exported(conn):
    a = add_article(conn, "Arappor flags STP tender in Chennai", "https://a.in/1", "2026-11-04T10:00:00+05:30")
    b = add_article(conn, "Corporation answers on road relaying", "https://b.in/1", "2026-11-06T10:00:00+05:30")
    cluster.build_events(conn, "2026-11")
    before = {r: cluster.event_of(conn, r) for r in (a, b)}
    add_article(conn, "December story", "https://e.in/1", "2026-12-03T10:00:00+05:30")
    cluster.build_events(conn, "2026-12")  # another month's events take the next ids
    copy = add_article(conn, "Arappor flags STP tender in Chennai", "https://c.in/1", "2026-11-04T12:00:00+05:30")
    new = add_article(conn, "Lake encroachment removed in Velachery", "https://d.in/1", "2026-11-09T10:00:00+05:30")
    cluster.build_events(conn, "2026-11")
    after = {r: cluster.event_of(conn, r) for r in (a, b)}
    assert after == before
    assert cluster.event_of(conn, copy) == before[a]
    assert cluster.event_of(conn, new) not in before.values()


def test_templated_headlines_with_different_figures_or_far_apart_are_not_joined(conn):
    t = "Power shutdown in Chennai on November {}: check the list of areas"
    a = add_article(conn, t.format(5), "https://a.in/p5", "2026-11-04T10:00:00+05:30", fingerprint=1)
    b = add_article(conn, t.format(12), "https://a.in/p12", "2026-11-11T10:00:00+05:30", fingerprint=1)
    c = add_article(conn, "Weekly lake desilting update for Chennai", "https://a.in/w1", "2026-11-02T10:00:00+05:30", fingerprint=2)
    d = add_article(conn, "Weekly lake desilting update for Chennai", "https://a.in/w2", "2026-11-23T10:00:00+05:30", fingerprint=2)
    e = add_article(conn, "Weekly lake desilting update for Chennai", "https://b.in/w2", "2026-11-23T18:00:00+05:30", fingerprint=2)
    cluster.build_events(conn, "2026-11")
    ev = {r: cluster.event_of(conn, r) for r in (a, b, c, d, e)}
    assert ev[a] != ev[b]          # same template, different figures
    assert ev[c] != ev[d]          # same title three weeks apart
    assert ev[d] == ev[e]          # same report syndicated the same day
