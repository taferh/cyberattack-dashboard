"""Downloads for structured sources that are more than one file (ADR 0023).

- `ransomware_live_months`: leak-site listings month by month since 2020 from ransomware.live's API, so the graph
  has the history and not only the latest listings. Past months are cached under the work folder and fetched once;
  the last two months are fetched again on every run, since listings arrive late.
- `hhs_breaches`: the US HHS Office for Civil Rights breach portal (breaches of health information affecting 500 or
  more people, reported by the organisation itself). The portal is a JSF page whose table is exported as CSV through
  a form post; both the current list and the archive are read.

Each returns plain records (dicts) for a converter. Network access goes through `get`/`post`, so tests can replace them.
"""

from __future__ import annotations

import csv
import html
import io
import json
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date
from http.cookiejar import CookieJar
from pathlib import Path

from .fetch import USER_AGENT

RANSOMWARE_LIVE = "https://api.ransomware.live/v2/victims/{year}/{month:02d}"
# Only listing metadata is cached; descriptions, screenshots and leak-site links are dropped at download (ADR 0021).
LISTING_FIELDS = ("post_title", "victim", "name", "group_name", "group", "discovered", "published", "date",
                  "attackdate", "country", "activity", "sector", "website", "domain")
HHS_PAGES = ["https://ocrportal.hhs.gov/ocr/breach/breach_report.jsf",
             "https://ocrportal.hhs.gov/ocr/breach/breach_report_hip.jsf"]  # current list, archive


def _get(url: str, timeout: float = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def months(since: date, until: date) -> list[tuple[int, int]]:
    out, y, m = [], since.year, since.month
    while (y, m) <= (until.year, until.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def ransomware_live_months(cache: Path, since: date = date(2020, 1, 1), today: date | None = None,
                           get: Callable[[str], bytes] = _get, pause: float = 1.0,
                           url: str = RANSOMWARE_LIVE) -> tuple[list[dict], dict]:
    """All listings since `since`. Returns (records, stats); a failed month is reported, not fatal."""
    today = today or date.today()
    cache.mkdir(parents=True, exist_ok=True)
    all_months = months(since, today)
    fresh = set(all_months[-2:])
    records: list[dict] = []
    stats = {"months": len(all_months), "fetched": 0, "cached": 0, "failed": []}
    for y, m in all_months:
        path = cache / f"{y}-{m:02d}.json"
        if path.exists() and (y, m) not in fresh:
            data = json.loads(path.read_text(encoding="utf-8"))
            stats["cached"] += 1
        else:
            try:
                data = json.loads(get(url.format(year=y, month=m)))
            except Exception as e:
                stats["failed"].append(f"{y}-{m:02d}: {type(e).__name__}: {str(e)[:120]}")
                if path.exists():
                    data = json.loads(path.read_text(encoding="utf-8"))
                else:
                    continue
            else:
                if isinstance(data, dict):  # some endpoints wrap the list
                    data = data.get("victims") or data.get("data") or []
                data = [{k: r[k] for k in LISTING_FIELDS if k in r} for r in data if isinstance(r, dict)]
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                stats["fetched"] += 1
                time.sleep(pause)
        records.extend(r for r in data if isinstance(r, dict))
    stats["records"] = len(records)
    return records, stats


# ---------------------------------------------------------------- HHS OCR breach portal

class _Session:
    """Cookies kept between the page and its form post, as JSF needs."""

    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def get(self, url: str) -> str:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with self.opener.open(req, timeout=120) as r:
            return r.read().decode("utf-8", "replace")

    def post(self, url: str, data: dict[str, str]) -> bytes:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(),
                                     headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"})
        with self.opener.open(req, timeout=300) as r:
            return r.read()


def csv_export_form(page: str) -> dict[str, str]:
    """The form fields that ask a JSF page for its CSV export: the form's hidden fields, the view state, and the
    id of the control whose link, title or image says CSV."""
    form = re.search(r'<form[^>]*\bid="([^"]+)"[^>]*>(.*?)</form>', page, re.S | re.I)
    if not form:
        raise ValueError("no form on the page")
    form_id, body = form.group(1), form.group(2)
    fields = {form_id: form_id}
    for m in re.finditer(r'<input[^>]*type="hidden"[^>]*>', body, re.I):
        name = re.search(r'name="([^"]+)"', m.group(0))
        value = re.search(r'value="([^"]*)"', m.group(0))
        if name:
            fields[html.unescape(name.group(1))] = html.unescape(value.group(1)) if value else ""
    if not any("ViewState" in k for k in fields):
        raise ValueError("no JSF view state on the page")
    control = None
    for m in re.finditer(r'<(a|button|input)\b([^>]*)>(.*?)(?:</\1>|(?=<))', body, re.S | re.I):
        attrs, inner = m.group(2), m.group(3)
        if re.search(r"csv", attrs + inner, re.I):
            cid = re.search(r'\bid="([^"]+)"', attrs)
            if cid:
                control = html.unescape(cid.group(1))
                break
    if not control:
        raise ValueError("no CSV export control on the page")
    fields[control] = control
    return fields


def parse_hhs_csv(data: bytes) -> list[dict]:
    text = data.decode("utf-8-sig", "replace")
    if "Name of Covered Entity" not in text[:2000]:
        raise ValueError("the export is not the breach CSV (the page may have changed)")
    return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(io.StringIO(text))]


def hhs_breaches(pages: list[str] = HHS_PAGES, session_factory=_Session) -> tuple[list[dict], dict]:
    records: list[dict] = []
    stats: dict = {"pages": {}}
    for url in pages:
        s = session_factory()
        try:
            rows = parse_hhs_csv(s.post(url, csv_export_form(s.get(url))))
        except Exception as e:
            stats["pages"][url] = f"failed: {type(e).__name__}: {str(e)[:160]}"
            continue
        stats["pages"][url] = len(rows)
        records.extend(rows)
    stats["records"] = len(records)
    return records, stats
