import io
import json

from rdflib import Dataset

from cyberkg import infer, ns, publish
from cyberkg.converters import leaksite
from cyberkg.extract import extract
from cyberkg.logos import fetch_logos, find_logo
from cyberkg.merge import merge
from cyberkg.model import IRI, Batch, Claim, Literal, date_lit
from cyberkg.rdf12 import to_nquads
from cyberkg.sources import Source
from cyberkg.validate import ontology_nquads

from conftest import FakeLLM, articles, load, to_lines


def graph_lines():
    lines = to_lines(leaksite.convert(load("leaksite.json"), tracker="testtracker", retrieved="2026-12-19"))
    for a in articles():
        lines += to_lines(extract(a, FakeLLM())[0])
    return lines


def test_merge_folds_news_into_leak_site_attacks():
    lines = graph_lines()
    res = merge(lines)
    r = res.rename
    hospital = ns.org_iri(domain="examplehospital.org")
    # the German article's name-keyed record folds into the leak-site record of the same company
    assert r[ns.org_iri(name="Muster Bau GmbH", country="DE")] == ns.org_iri(name="Muster Bau", country="DE") or \
        r[ns.org_iri(name="Muster Bau", country="DE")] == ns.org_iri(name="Muster Bau GmbH", country="DE")
    # LockBit 3.0 (leak site) and LockBit (news) are one group
    assert r.get(ns.group_iri("LockBit 3.0")) == ns.group_iri("LockBit") or r.get(ns.group_iri("LockBit")) == ns.group_iri("LockBit 3.0")
    # each news attack folds into the leak-site attack on the same victim
    news_hospital = ns.attack_iri("news", articles()[0].url, "0")
    leak_hospital = ns.attack_iri(hospital, ns.group_iri("akira"), "2024-03-02")
    assert r[leak_hospital] == news_hospital or r.get(news_hospital) == leak_hospital
    assert res.stats["attacks folded"] == 2 and not res.review


def test_merge_review_queue_for_conflicting_groups():
    src = Source("t", "t", "news", "https://x.example/")
    b = Batch()
    src.describe(b)
    org = IRI(ns.org_iri(domain="acme.example"))
    b.typed(org, "Organisation")
    for i, (grp, day) in enumerate([("Akira", "2024-01-01"), ("Play", "2024-01-20"), ("Akira", "2024-06-01")]):
        a = IRI(ns.attack_iri("t", str(i)))
        b.typed(a, "Attack")
        g = IRI(ns.group_iri(grp))
        b.typed(g, "AttackerGroup")
        b.label(g, grp)
        for p, o in (("victim", org), ("attackedBy", g), ("attackDate", date_lit(day))):
            b.claim(Claim(a, IRI(ns.cy(p)), o, src.iri, "confirmed", "t", record=str(i)))
    res = merge(to_lines(b))
    assert res.stats["attacks folded"] == 0
    assert [x["why"] for x in res.review] == ["close in time but naming different attacker groups"]


def _dataset(lines, rename=None):
    buf = io.StringIO()
    to_nquads(lines, buf, rename)
    ontology_nquads(buf)
    ds = Dataset(default_union=True)
    ds.parse(data=buf.getvalue(), format="nquads")
    return lambda q: [{str(k): str(v) for k, v in row.asdict().items() if v is not None} for row in ds.query(q)]


def test_infer_campaign_and_rollup():
    src = Source("t", "t", "news", "https://x.example/")
    b = Batch()
    src.describe(b)
    g, v = IRI(ns.group_iri("Akira")), IRI(ns.vulnerability_iri("CVE-2024-0001"))
    b.typed(g, "AttackerGroup")
    b.label(g, "Akira")
    b.typed(v, "Vulnerability")
    b.state(v, ns.cy("cveId"), Literal("CVE-2024-0001"))
    parent = IRI(ns.org_iri(domain="parent.example"))
    b.typed(parent, "Organisation")
    for i, day in enumerate(["2024-01-01", "2024-01-25", "2024-02-20", "2024-06-01"]):
        org, a = IRI(ns.org_iri(domain=f"v{i}.example")), IRI(ns.attack_iri("t", str(i)))
        b.typed(org, "Organisation")
        b.typed(a, "Attack")
        for s, p, o in ((a, "victim", org), (a, "attackedBy", g), (a, "exploits", v), (a, "attackDate", date_lit(day))):
            b.claim(Claim(s, IRI(ns.cy(p)), o, src.iri, "attributed", "t", record=f"{i}{p}"))
    b.claim(Claim(IRI(ns.org_iri(domain="v0.example")), IRI(ns.cy("parentOrganisation")), parent, src.iri, "confirmed", "t", record="p"))
    out, stats = infer.run(_dataset(to_lines(b)))
    assert stats["campaigns proposed"] == 1 and stats["campaign-cve-group"] == 3  # the June attack is too late
    assert stats["rollup-parent"] == 1
    assert all(c.grade == "inferred" and c.rule and len(c.rests_on) == 2 for c in out.claims)
    from cyberkg.validate import validate
    ok, report = validate(to_lines(b) + to_lines(out))
    assert ok, report


def test_publication_filter(tmp_path):
    lines = graph_lines()
    res = merge(lines)
    merged = to_lines(res.statements())
    out = tmp_path / "public.nt"
    report = publish.publish(lambda: iter(lines + merged), str(out), res.rename)
    assert report["problems"] == []
    text = out.read_text()
    hospital = ns.org_iri(domain="examplehospital.org")
    assert hospital in text and "Example Hospital" in text            # confirmed by the victim: named
    assert "Muster Bau" in text                                         # confirmed by the victim: named
    assert "Acme" not in text and "acme" not in text.lower()            # only claimed by attackers: anonymous
    assert "/org/anon/" in text and ns.vocab("sector", "healthcare") in text
    assert "blog.example.net" not in text                               # the source naming it loses its URL
    assert "testtracker|" not in text                                   # leak-site records lose the victim name
    assert ".onion" not in text
    assert report["plan"]["organisations anonymous"] >= 1


def test_individuals_and_people_are_never_named(tmp_path):
    src = Source("t", "t", "news", "https://x.example/")
    b = Batch()
    src.describe(b)
    for i, (name, individual) in enumerate([("Dr. Anna Weber", False), ("Smith Plumbing", True), ("Globex", False)]):
        org, a = IRI(ns.org_iri(name=name, country="GB")), IRI(ns.attack_iri("p", str(i)))
        b.typed(org, "Organisation")
        b.typed(a, "Attack")
        q = f"{name} confirmed it was attacked"
        b.claim(Claim(a, IRI(ns.cy("victim")), org, src.iri, "confirmed", "t", speaker="victim", quote=q))
        b.claim(Claim(org, IRI(ns.cy("nameMentioned")), Literal(name), src.iri, "confirmed", "t", speaker="victim", quote=q))
        if individual:
            b.claim(Claim(org, IRI(ns.cy("isIndividual")), Literal("true", ns.XSD + "boolean"), src.iri, "claimed", "t", quote=q))
    out = tmp_path / "p.nt"
    report = publish.publish(lambda: iter(to_lines(b)), str(out))
    text = out.read_text()
    assert report["problems"] == [] and "Globex" in text
    assert "Weber" not in text and "Smith" not in text


def test_logos_only_from_declared_icons(tmp_path):
    page = b'<html><head><link rel="icon" sizes="32x32" href="/i32.png"><link rel="apple-touch-icon" href="/touch.png"></head></html>'
    files = {"https://examplehospital.org/": (page, "text/html"),
             "https://examplehospital.org/touch.png": (b"\x89PNG" + b"0" * 200, "image/png")}
    got = find_logo("examplehospital.org", files.get)
    assert got and got[2].endswith("/touch.png") and got[1] == "png"
    b, index = fetch_logos({ns.org_iri(domain="examplehospital.org"): "examplehospital.org", "x": "nologo.example"},
                           tmp_path, files.get, today="2026-12-19")
    assert len(b.statements) == 1 and index["nologo.example"]["missing"]
    assert json.loads((tmp_path / "index.json").read_text())["examplehospital.org"]["source"].endswith("touch.png")


def test_replay_config_reads_recorded_answers(tmp_path):
    from cyberkg.pipeline import Replay
    from conftest import FIXTURES
    r = Replay(str(FIXTURES / "llm-answers.json"))
    assert r("s", "URL: https://zeitung.example.de/2023/07/20/cyberangriff-muster-bau", {"properties": {"incidents": {}}})["incidents"]
    assert r("s", "titles", {"properties": {"decisions": {}}}) == {"decisions": []}
