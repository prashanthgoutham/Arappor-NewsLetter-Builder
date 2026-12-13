"""Static checks that an HTML newsletter will survive Gmail / Outlook."""
from __future__ import annotations

import re
from html.parser import HTMLParser


class _Scan(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, {k: (v or "") for k, v in attrs}))


_BAD_CSS = [(re.compile(r"display\s*:\s*(flex|grid|inline-flex)", re.I), "display:flex/grid"),
            (re.compile(r"position\s*:\s*(absolute|fixed|relative|sticky)", re.I), "position:absolute/fixed")]


def check_email_html(html: str, final: bool) -> list[str]:
    problems: list[str] = []
    p = _Scan()
    p.feed(html)
    for tag, attrs in p.tags:
        style = attrs.get("style", "")
        if tag == "script":
            problems.append("contains <script> (stripped by email clients)")
        if tag == "link" and "stylesheet" in attrs.get("rel", "").lower():
            problems.append("links an external stylesheet")
        for rx, name in _BAD_CSS:
            if rx.search(style):
                problems.append(f"<{tag}> uses {name} (flex/grid and position are unsupported in Outlook)")
        if tag == "img":
            src = attrs.get("src", "")
            if "alt" not in attrs:
                problems.append(f"image without alt text: {src[:80]}")
            if final and not src.startswith("https://"):
                problems.append(f"image src is not an absolute https URL: {src[:80]}")
            if src.startswith("data:"):
                problems.append("data: image URI (blocked by Gmail)")
        if tag == "a" and "href" in attrs:  # <a name=...> anchors carry no link
            href = attrs["href"]
            if not (href.startswith(("https://", "http://", "mailto:", "#"))):
                problems.append(f"link is not absolute: {href[:80]}")
        if tag == "table":
            w = attrs.get("width", "")
            if w.isdigit() and int(w) > 600:
                problems.append(f"table wider than 600px ({w})")
    return sorted(set(problems), key=problems.index)
