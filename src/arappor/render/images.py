"""Images that may appear in the newsletter: the logo, Arappor's own post media, and explicitly permitted images.

Publisher photographs are never downloaded unless marked permitted (`arappor image permit`).
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx
from PIL import Image

from ..db import resolve_ref
from ..http import USER_AGENT

MAX_W = 1200  # 2x the 600px email column


@dataclass
class ImageInfo:
    file: str
    url: str
    alt: str
    caption: str
    attribution: str
    link: str
    width: int
    height: int
    source_url: str = ""


def download(url: str) -> bytes | None:
    try:
        r = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True)
        return r.content if r.status_code == 200 and r.content else None
    except httpx.HTTPError:
        return None


def _trim_letterbox(im: Image.Image) -> Image.Image:
    """Crop near-black bars above and below the picture (YouTube's 4:3 hqdefault thumbnails)."""
    grey = im.convert("L")
    w, h = grey.size
    def dark(y):
        return grey.crop((0, y, w, y + 1)).getextrema()[1] < 24
    top = 0
    while top < h // 4 and dark(top):
        top += 1
    bottom = h
    while bottom > h - h // 4 and dark(bottom - 1):
        bottom -= 1
    if (top < 4 and h - bottom < 4) or dark(top) or dark(bottom - 1):
        return im  # no bars, or the whole picture is dark: leave it alone
    return im.crop((0, top, w, bottom))


def _save_jpeg(data: bytes, path: Path) -> tuple[int, int] | None:
    try:
        im = _trim_letterbox(Image.open(io.BytesIO(data)).convert("RGB"))
    except Exception:
        return None
    if im.width > MAX_W:
        im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
    im.save(path, "JPEG", quality=82, optimize=True, progressive=True)
    return im.width, im.height


def permit(conn, url: str, basis: str, attribution: str, alt: str = "", caption: str = "") -> int:
    """Record that an image may be reproduced (e.g. a licensed publisher photo), and on what basis."""
    if not basis.strip():
        raise ValueError("say on what basis the image may be used (licence, written permission, own photo)")
    conn.execute("insert into images(url, source, permitted, basis, attribution, alt, caption) values(?,?,?,?,?,?,?) "
                 "on conflict(url) do update set permitted=1, basis=excluded.basis, attribution=excluded.attribution, "
                 "alt=excluded.alt, caption=excluded.caption", (url, "permit", 1, basis, attribution, alt, caption))
    conn.commit()
    return conn.execute("select id from images where url=?", (url,)).fetchone()[0]


def make_logo(cfg, outdir: Path) -> tuple[int, int]:
    src = cfg.root / cfg.newsletter.get("logo", "assets/arappor-logo.webp")
    im = Image.open(src).convert("RGBA")
    for name, size in (("logo.png", 120), ("logo@2x.png", 240)):
        im.resize((size, size), Image.LANCZOS).save(outdir / name, "PNG", optimize=True)
    return 120, 120


def _youtube_thumb(post_url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/shorts/)([\w-]{6,})", post_url or "")
    return f"https://i.ytimg.com/vi/{m.group(1)}/hqdefault.jpg" if m else ""


def _source_for(conn, ref: str) -> tuple[str, str, str, str] | None:
    """(image url, attribution, link, default alt) for an image_ref, or None when not usable."""
    if ref.startswith("img:"):
        row = conn.execute("select * from images where id=? and permitted=1", (ref[4:],)).fetchone()
        return (row["url"], row["attribution"] or "", row["url"], row["alt"] or "") if row else None
    rec = resolve_ref(conn, ref)
    if rec is None:
        return None
    if rec["kind"] == "social":
        url = (rec.get("media_urls") or "").split(",")[0].strip() or _youtube_thumb(rec["url"])
        platform = {"x": "X", "youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}.get(rec["platform"], rec["platform"])
        text = (rec.get("text") or "").split("\n")[0][:120]
        who = f"@{rec['account']}" if rec.get("account") else "Arappor Iyakkam"
        return (url, f"{who} on {platform}", rec["url"], text) if url else None
    url = rec.get("image_url") or ""
    row = conn.execute("select * from images where url=? and permitted=1", (url,)).fetchone() if url else None
    if row is None:
        return None
    return url, row["attribution"] or rec.get("publication", ""), rec["url"], row["alt"] or rec.get("title", "")


def image_refs(doc: dict) -> list[tuple[str, str]]:
    """(ref, caption) pairs used by an issue: cover, stories and social cards."""
    out: list[tuple[str, str]] = []
    cover = doc.get("cover") or {}
    if cover.get("image_ref"):
        out.append((cover["image_ref"], cover.get("dek", "")))
    for sec in doc.get("sections", []):
        for st in sec.get("stories", []):
            if st.get("image_ref"):
                out.append((st["image_ref"], st.get("headline", "")))
    for s in doc.get("social", []):
        out.append((s["ref"], s.get("context", "")))
    return out


def prepare_images(conn, cfg, doc: dict, outdir: Path, final: bool) -> tuple[dict[str, ImageInfo], list[str]]:
    folder = outdir / "newsletter-images"
    folder.mkdir(parents=True, exist_ok=True)
    base = cfg.newsletter.get("image_base_url", "") if final else ""
    url_for = (lambda f: base + f) if base else (lambda f: f"../newsletter-images/{f}")
    warnings: list[str] = []
    w, h = make_logo(cfg, folder)
    infos = {"logo": ImageInfo("logo@2x.png", url_for("logo@2x.png"), "Arappor Iyakkam logo", "", "Arappor Iyakkam",
                               cfg.newsletter.get("website", "https://arappor.org"), w, h)}
    for ref, caption in image_refs(doc):
        if ref in infos:
            continue
        src = _source_for(conn, ref)
        if src is None:
            continue
        url, attribution, link, alt = src
        data = download(url)
        fname = re.sub(r"[^\w]", "_", ref) + ".jpg"
        size = _save_jpeg(data, folder / fname) if data else None
        if size is None:
            warnings.append(f"could not fetch image for {ref} ({url[:80]}); shown without it")
            continue
        infos[ref] = ImageInfo(fname, url_for(fname), alt or caption or attribution, caption, attribution, link, *size,
                               source_url=url)
    (folder / "attribution.json").write_text(
        json.dumps({k: asdict(v) for k, v in infos.items()}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    return infos, warnings
