from arappor.commands import install_skill

from .conftest import ROOT


def test_skill_install_copies_skill_and_references(tmp_path):
    dest = install_skill(ROOT, tmp_path / "arappor-newsletter")
    text = (dest / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: arappor-newsletter\n")
    assert "Gate 1" in text and "Gate 2" in text and "thenewsminute.com" in text
    assert (dest / "references" / "editorial.md").exists() and (dest / "references" / "schemas.md").exists()
    install_skill(ROOT, dest)  # reinstall replaces cleanly
