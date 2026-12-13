from pathlib import Path

import yaml


def test_load_config_reads_all_sources(cfg):
    by_id = {s.id: s for s in cfg.sources}
    assert by_id["hindu-chennai"].mechanism == "rss"
    assert by_id["arappor-site"].filter == "none"
    assert by_id["gnews-thenewsminute"].fetch_pages is False
    assert cfg.schedule.timezone == "Asia/Kolkata"
    assert cfg.schedule.days == [1, 5, 10, 15, 20, 25, "last"]
    assert cfg.newsletter["donate_url"] == "https://donate.arappor.org"
    assert "அறப்போர்" in cfg.keywords.arappor_names


def test_secret_reads_env_not_yaml(root, monkeypatch):
    from arappor.config import secret

    for f in (root / "config").glob("*.yaml"):
        text = f.read_text(encoding="utf-8")
        assert "sk-" not in text
        assert "EAA" not in text  # Meta tokens
    monkeypatch.setenv("ARAPPOR_TEST_SECRET", "abc123")
    assert secret("ARAPPOR_TEST_SECRET") == "abc123"
    assert secret("ARAPPOR_DOES_NOT_EXIST") is None
