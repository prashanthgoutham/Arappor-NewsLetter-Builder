"""Load the plain-text configuration (config/*.yaml) and secrets (.env / environment)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class SourceConfig:
    id: str
    name: str
    kind: str  # news | social | arappor
    mechanism: str
    url: str = ""
    publication: str = ""
    platform: str = ""
    account: str = ""
    filter: str = "keywords"  # keywords | none
    fetch_pages: bool = True
    enabled: bool = True
    params: dict = field(default_factory=dict)


@dataclass
class Keywords:
    topics: dict[str, list[str]]
    locations: list[str]
    arappor_names: list[str]

    def all_terms(self) -> list[str]:
        out: list[str] = []
        for terms in self.topics.values():
            out.extend(terms)
        return out


@dataclass
class Schedule:
    days: list
    times: list[str]
    timezone: str = "Asia/Kolkata"
    sources: object = "all"
    newsletter_mode: str = "manual"
    period: str = "calendar_month"


@dataclass
class Config:
    root: Path
    sources: list[SourceConfig]
    keywords: Keywords
    schedule: Schedule
    newsletter: dict
    no_fetch_domains: list[str] = field(default_factory=list)

    def source(self, source_id: str) -> SourceConfig:
        for s in self.sources:
            if s.id == source_id:
                return s
        raise KeyError(source_id)

    @property
    def db_path(self) -> Path:
        return self.root / "data" / "arappor.db"


def _read(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_env(root: Path) -> None:
    """Load KEY=value lines from root/.env into os.environ without overriding existing values."""
    env = root / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.removeprefix("export ").strip()
        os.environ.setdefault(key, value.strip().strip('"').strip("'"))


_ROOT_FOR_ENV: Path | None = None


def secret(name: str) -> str | None:
    if _ROOT_FOR_ENV is not None:
        load_env(_ROOT_FOR_ENV)
    value = os.environ.get(name)
    return value or None


_SECRET_NAME = re.compile(r"(TOKEN|KEY|SECRET|PASSWORD|AUTH|CT0)", re.I)
_SECRET_PARAM = re.compile(r"((?:access_token|api_key|key|token)=)[^&\s\"']+", re.I)


def redact(text: str) -> str:
    """Remove secret values (from the environment / .env) and token-like URL parameters from text."""
    text = _SECRET_PARAM.sub(r"\1***", text or "")
    for name, value in os.environ.items():
        if value and len(value) >= 6 and _SECRET_NAME.search(name) and value in text:
            text = text.replace(value, "***")
    return text


def load_config(root: Path) -> Config:
    global _ROOT_FOR_ENV
    root = Path(root)
    _ROOT_FOR_ENV = root
    load_env(root)
    c = root / "config"
    src_doc = _read(c / "sources.yaml")
    src = src_doc.get("sources", [])
    kw = _read(c / "keywords.yaml")
    sch = _read(c / "schedule.yaml")
    nl = _read(c / "newsletter.yaml")
    return Config(
        root=root,
        sources=[SourceConfig(**s) for s in src],
        keywords=Keywords(
            topics=kw.get("topics", {}),
            locations=kw.get("locations", []),
            arappor_names=kw.get("arappor_names", []),
        ),
        schedule=Schedule(**sch),
        newsletter=nl,
        no_fetch_domains=src_doc.get("no_fetch_domains", []),
    )
