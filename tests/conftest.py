from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def root() -> Path:
    return ROOT


@pytest.fixture
def cfg():
    from arappor.config import load_config

    return load_config(ROOT)


@pytest.fixture
def conn(tmp_path):
    from arappor import db

    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()
