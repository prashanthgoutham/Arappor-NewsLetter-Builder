"""Small helpers to seed a test database."""
import json


def add_article(conn, title, url, published_at, relevant=1, mentions=0, description="", publication="The Hindu",
                fingerprint=None, source_id="hindu-chennai"):
    from arappor.normalize import fingerprint as fp

    cur = conn.execute(
        "insert into articles(source_id,url,canonical_url,title,publication,published_at,description,relevant,"
        "mentions_arappor,fingerprint,retrieved_at,via) values(?,?,?,?,?,?,?,?,?,?,?,?)",
        (source_id, url, url, title, publication, published_at, description, relevant, mentions,
         str(fingerprint if fingerprint is not None else fp(title)), "2026-12-01T00:00:00+05:30", "rss"))
    conn.commit()
    return f"a{cur.lastrowid}"


def add_post(conn, text, url, published_at, platform="x", account="Arappor", linked=(), official=True):
    cur = conn.execute(
        "insert into social_posts(source_id,platform,account,post_url,published_at,text,linked_urls,engagement,retrieved_at,via)"
        " values(?,?,?,?,?,?,?,?,?,?)",
        ("last30days-x", platform, account, url, published_at, text, json.dumps(list(linked)),
         json.dumps({"official": official}), "2026-12-01T00:00:00+05:30", "last30days"))
    conn.commit()
    return f"s{cur.lastrowid}"
