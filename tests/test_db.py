from arappor import db

TABLES = {
    "sources", "scan_runs", "articles", "social_posts", "events", "event_items",
    "stories", "story_events", "timeline", "images", "issues", "selections", "citations",
}


def test_connect_creates_tables(conn):
    names = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert TABLES <= names


def test_connect_is_idempotent(tmp_path):
    db.connect(tmp_path / "x.db").close()
    db.connect(tmp_path / "x.db").close()


def test_ref_roundtrip(conn):
    cur = conn.execute(
        "insert into articles(source_id,url,canonical_url,title,retrieved_at) values(?,?,?,?,?)",
        ("s", "https://a.in/x", "https://a.in/x", "T", "2026-11-01T00:00:00+05:30"),
    )
    aid = cur.lastrowid
    cur = conn.execute(
        "insert into social_posts(source_id,platform,post_url,retrieved_at) values(?,?,?,?)",
        ("x", "x", "https://x.com/Arappor/status/1", "2026-11-01T00:00:00+05:30"),
    )
    sid = cur.lastrowid
    assert db.ref_for("article", aid) == f"a{aid}"
    assert db.resolve_ref(conn, f"a{aid}")["url"] == "https://a.in/x"
    assert db.resolve_ref(conn, f"s{sid}")["url"] == "https://x.com/Arappor/status/1"
    assert db.resolve_ref(conn, "a999") is None
    assert db.resolve_ref(conn, "zz") is None
