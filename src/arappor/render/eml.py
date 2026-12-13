"""A draft .eml with images embedded as CID parts, ready to open in Outlook / import and forward.

No From/To headers are written: the person sending fills those in their mail client.
"""
from __future__ import annotations

import mimetypes
import re
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path


def render_eml(html: str, images: dict, image_dir: Path, path: Path, subject: str) -> Path:
    image_dir = Path(image_dir)
    files = {info.file: info for info in images.values()}

    def to_cid(m):
        src = m.group(2)
        name = src.rsplit("/", 1)[-1]
        return f'{m.group(1)}cid:{name}"' if name in files and (image_dir / name).exists() else m.group(0)

    html = re.sub(r'(<img\b[^>]*?\bsrc=")([^"]+)"', to_cid, html)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["X-Unsent"] = "1"  # Outlook opens it as a draft
    msg.set_content(html, subtype="html")
    for name in sorted(files):
        p = image_dir / name
        if not p.exists() or f"cid:{name}" not in html:
            continue
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        maintype, subtype = ctype.split("/")
        msg.add_related(p.read_bytes(), maintype=maintype, subtype=subtype, cid=f"<{name}>", filename=name,
                              disposition="inline")
    path = Path(path)
    path.write_bytes(msg.as_bytes(policy=SMTP))
    return path
