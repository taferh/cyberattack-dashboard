"""The multi-file feeds (ransomware.live month by month, the HHS OCR breach portal) and the HHS converter.
All records here are fictional; nothing is downloaded."""

import json
from datetime import date, datetime
from pathlib import Path

from conftest import FIXTURES, to_lines
from cyberkg import feeds, ns, pipeline
from cyberkg.converters import hhs_breach
from cyberkg.publish import plan
from cyberkg.validate import validate


def hhs_rows():
    return feeds.parse_hhs_csv((FIXTURES / "hhs-breach.csv").read_bytes())


def test_months():
    assert feeds.months(date(2025, 11, 1), date(2026, 2, 3)) == [(2025, 11), (2025, 12), (2026, 1), (2026, 2)]


def test_ransomware_live_months_cache_and_refresh(tmp_path):
    calls = []

    def get(url):
        calls.append(url)
        y, m = url.rsplit("/", 2)[-2:]
        return json.dumps([{"post_title": f"victim-{y}-{m}.example", "group_name": "examplegroup",
                            "discovered": f"{y}-{m}-05 10:00:00", "post_url": "http://abc.onion/leak",
                            "description": "leaked description"}]).encode()

    recs, stats = feeds.ransomware_live_months(tmp_path, since=date(2026, 9, 1), today=date(2026, 12, 20),
                                               get=get, pause=0)
    assert stats["fetched"] == 4 and stats["records"] == 4 and len(calls) == 4
    cached = (tmp_path / "2026-09.json").read_text()
    assert "onion" not in cached and "leaked description" not in cached  # only listing metadata is kept
    calls.clear()
    recs, stats = feeds.ransomware_live_months(tmp_path, since=date(2026, 9, 1), today=date(2026, 12, 20),
                                               get=get, pause=0)
    assert [u.rsplit("/", 2)[-2:] for u in calls] == [["2026", "11"], ["2026", "12"]]  # last two months again
    assert stats["cached"] == 2 and len(recs) == 4


def test_ransomware_live_month_failure_is_reported(tmp_path):
    def get(url):
        if url.endswith("/10"):
            raise OSError("boom")
        return b"[]"

    recs, stats = feeds.ransomware_live_months(tmp_path, since=date(2026, 9, 1), today=date(2026, 10, 2),
                                               get=get, pause=0)
    assert recs == [] and stats["failed"] and "2026-10" in stats["failed"][0]


def test_csv_export_form():
    fields = feeds.csv_export_form((FIXTURES / "hhs-page.html").read_text())
    assert fields["ocrForm:j_idt22"] == "ocrForm:j_idt22"  # the CSV control, not the PDF one
    assert "ocrForm:j_idt20" not in fields
    assert fields["javax.faces.ViewState"] == "-123:456&x"
    assert fields["ocrForm"] == "ocrForm"


def test_hhs_breaches_with_fake_session():
    page = (FIXTURES / "hhs-page.html").read_text()
    csv_bytes = (FIXTURES / "hhs-breach.csv").read_bytes()
    posted = []

    class Fake:
        def get(self, url):
            return page

        def post(self, url, data):
            posted.append(data)
            return csv_bytes if "hip" not in url else b"<html>error</html>"

    recs, stats = feeds.hhs_breaches(session_factory=Fake)
    assert len(recs) == 6 and stats["records"] == 6
    assert "failed" in stats["pages"][feeds.HHS_PAGES[1]]  # a changed page is reported, not fatal
    assert all("javax.faces.ViewState" in d for d in posted)


def test_hhs_converter():
    b = hhs_breach.convert(hhs_rows() + hhs_rows(), retrieved="2026-12-20")
    assert b.stats == {"kept": 3, "not_hacking": 2, "too_old": 2, "incomplete": 0, "person_like": 2, "duplicate": 3}
    assert all(c.grade == "confirmed" and c.speaker == "victim" for c in b.claims)
    text = "".join(to_lines(b))
    assert "Jane Example" not in text and "Dr Someone" not in text  # people are never named
    lakeside = ns.org_iri(name="Lakeside Example Health System", country="US")
    by_p = {}
    for c in b.claims:
        by_p.setdefault(c.p.value.rsplit("#", 1)[-1].rsplit("/", 1)[-1], []).append(c)
    assert {c.o.value for c in by_p["recordsLeaked"]} == {"120500", "2300", "900"}
    assert sorted(c.o.value for c in by_p["disclosureDate"]) == ["2021-11-02", "2023-07-30", "2024-03-14"]
    sectors = {c.s.value for c in by_p["sector"]}
    assert lakeside in sectors and ns.org_iri(name="Example Billing Services LLC", country="US") not in sectors
    ok, report = validate(to_lines(b))
    assert ok, report


def test_hhs_victims_are_named():
    pl = plan(lambda: iter(to_lines(hhs_breach.convert(hhs_rows()))))
    assert len(pl.named) == 3 and not pl.anon_orgs


def test_pipeline_uses_fetchers(tmp_path, monkeypatch):
    rows = hhs_rows()
    monkeypatch.setitem(pipeline.FETCHERS, "hhs-ocr", lambda run, spec, name: (rows, {"records": len(rows)}))
    monkeypatch.setitem(pipeline.FETCHERS, "ransomware-live-months", lambda run, spec, name: ([], {"failed": ["x"]}))
    run = pipeline.Run(tmp_path, datetime(2026, 12, 13), datetime(2026, 12, 20), llm=object())
    run.structured([{"converter": "hhs-breach", "fetch": "hhs-ocr"},
                    {"converter": "leaksite", "tracker": "ransomware.live", "fetch": "ransomware-live-months"}])
    step = run.report["steps"]["structured"]
    assert step["hhs-breach"]["kept"] == 3 and step["hhs-breach"]["download"] == {"records": 6}
    assert (tmp_path / "rdf/hhs-breach.nt").exists()
    assert "download failed" in step["ransomware.live"]
