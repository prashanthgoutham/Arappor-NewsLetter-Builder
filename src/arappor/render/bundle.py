"""Zip the month's deliverables (both editions, images, sources CSV, research notes) for hand-off."""
from __future__ import annotations

import zipfile
from pathlib import Path

INCLUDE_DIRS = ("en", "ta", "newsletter-images")
INCLUDE_FILES = ("newsletter-sources.csv", "newsletter-research.md")


def make_bundle(cfg, month: str, conn=None) -> Path:
    """With a database connection, only editions whose final render is done (status 'rendered') are included."""
    base = cfg.root / "issues" / month
    out = base / "bundle.zip"
    dirs = list(INCLUDE_DIRS)
    if conn is not None:
        rendered = {r[0] for r in conn.execute("select language from issues where month=? and status='rendered'", (month,))}
        dirs = [d for d in dirs if d not in ("en", "ta") or d in rendered]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for d in dirs:
            for p in sorted((base / d).rglob("*")) if (base / d).exists() else []:
                if p.is_file():
                    z.write(p, p.relative_to(base).as_posix())
        for f in INCLUDE_FILES:
            if (base / f).exists():
                z.write(base / f, f)
    return out
