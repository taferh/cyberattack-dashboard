"""Logos for named victims (ADR 0025): fetched from the organisation's own site, stored with the dashboard.

Only organisations the publication filter names get a logo; anonymous victims and attacker groups never do.
The logo is the site's declared icon (apple-touch-icon, then the largest declared icon, then /favicon.ico),
saved under the site's logo folder with its source URL and retrieval date. A missing logo falls back to the
sector icon in the views.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from collections.abc import Callable
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from . import ns
from .model import IRI, Batch, Literal

USER_AGENT = "cyberattack-dashboard logo fetcher (+https://taferh.github.io/cyberattack-dashboard/)"
MAX_BYTES = 500_000
TYPES = {"image/png": "png", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico", "image/svg+xml": "svg",
         "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


class _Icons(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[tuple[int, str]] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower()
            if "apple-touch-icon" in rel:
                self.found.append((1000, a["href"]))
            elif "icon" in rel:
                m = re.match(r"(\d+)x\d+", a.get("sizes", ""))
                self.found.append((int(m.group(1)) if m else 16, a["href"]))
        elif tag == "meta" and a.get("property", "").lower() == "og:logo" and a.get("content"):
            self.found.append((900, a["content"]))


def _get(url: str, timeout: float = 20) -> tuple[bytes, str] | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(MAX_BYTES + 1), (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    except Exception:
        return None


def find_logo(domain: str, get: Callable[[str], tuple[bytes, str] | None] = _get) -> tuple[bytes, str, str] | None:
    """(bytes, extension, source URL) of the best logo the site declares, or None."""
    home = f"https://{domain}/"
    page = get(home)
    candidates: list[str] = []
    if page and "html" in page[1]:
        p = _Icons()
        p.feed(page[0][:MAX_BYTES].decode("utf-8", errors="replace"))
        candidates += [urljoin(home, href) for _, href in sorted(p.found, key=lambda x: -x[0])]
    candidates += [urljoin(home, "/apple-touch-icon.png"), urljoin(home, "/favicon.ico")]
    for url in dict.fromkeys(candidates):
        got = get(url)
        if not got or len(got[0]) > MAX_BYTES or len(got[0]) < 100:
            continue
        ext = TYPES.get(got[1]) or ("ico" if url.endswith(".ico") else None)
        if ext:
            return got[0], ext, url
    return None


def fetch_logos(named: dict[str, str], folder: Path, get=_get, today: str | None = None) -> tuple[Batch, dict]:
    """named: organisation IRI → domain. Writes files and an index; returns schema:logo statements."""
    folder.mkdir(parents=True, exist_ok=True)
    index_path = folder / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    b = Batch()
    for org, domain in sorted(named.items()):
        entry = index.get(domain)
        if entry is None:
            found = find_logo(domain, get)
            if not found:
                index[domain] = {"missing": True, "checked": today or date.today().isoformat()}
                continue
            data, ext, src = found
            name = f"{hashlib.sha256(domain.encode()).hexdigest()[:16]}.{ext}"
            (folder / name).write_bytes(data)
            entry = index[domain] = {"file": name, "source": src, "retrieved": today or date.today().isoformat()}
        if entry.get("file"):
            b.state(IRI(org), ns.SCHEMA + "logo", Literal(f"logos/{entry['file']}"))
    index_path.write_text(json.dumps(index, indent=1, sort_keys=True))
    return b, index
