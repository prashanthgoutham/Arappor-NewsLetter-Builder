"""Zip the month's deliverables (both editions, images, sources CSV, research notes) for hand-off."""
from __future__ import annotations

import zipfile
from pathlib import Path

INCLUDE_DIRS = ("en", "ta", "newsletter-images")
INCLUDE_FILES = ("newsletter-sources.csv", "newsletter-research.md")


def make_bundle(cfg, month: str) -> Path:
    base = cfg.root / "issues" / month
    out = base / "bundle.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for d in INCLUDE_DIRS:
            for p in sorted((base / d).rglob("*")) if (base / d).exists() else []:
                if p.is_file():
                    z.write(p, p.relative_to(base).as_posix())
        for f in INCLUDE_FILES:
            if (base / f).exists():
                z.write(base / f, f)
    return out
