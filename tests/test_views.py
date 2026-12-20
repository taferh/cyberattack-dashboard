import io

import pytest

from cyberkg import views
from cyberkg.synth import generate
from test_checks import dataset


@pytest.fixture(scope="module")
def files():
    buf = io.StringIO()
    generate(buf, claims=400, seed=3)
    ds = dataset(buf.getvalue().splitlines(keepends=True))
    return views.build(lambda q: [{str(k): str(v) for k, v in r.asdict().items() if v is not None} for r in ds.query(q)])


def test_one_row_per_attack_with_short_ids(files):
    a = files["attacks.json"]
    rows = [dict(zip(a["columns"], r)) for r in a["rows"]]
    assert rows and len({r["id"] for r in rows}) == len(rows) == files["meta.json"]["attacks"]
    assert all(r["id"].startswith("attack/") for r in rows)
    assert all(g.startswith("group/") for r in rows for g in r["groups"])
    assert all(t.startswith("attack-type/") for r in rows for t in r["types"])
    assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True)
    assert all(r["victim_grade"] in views.GRADES for r in rows)


def test_names_only_for_labelled_victims_and_labels_for_used_keys(files):
    a = files["attacks.json"]
    rows = [dict(zip(a["columns"], r)) for r in a["rows"]]
    assert all((r["victim"] is not None) == r["named"] for r in rows)
    assert all(r["logo"] is None for r in rows if not r["named"])
    used = {k for r in rows for c in ("types", "groups", "sector") for k in (r[c] if isinstance(r[c], list) else [r[c]]) if k}
    assert used <= set(a["dict"]) and all(a["dict"][k].get("name") for k in used)


def test_best_grade():
    assert views.best_grade({"claimed", "attributed"}) == "attributed"
    assert views.best_grade({"inferred"}) == "inferred"
    assert views.best_grade(set()) is None


def test_views_of_the_public_graph_name_only_published_victims(tmp_path):
    import json

    from cyberkg import publish
    from cyberkg.merge import merge
    from conftest import to_lines
    from test_merge_publish import graph_lines

    lines = graph_lines()
    res = merge(lines)
    out = tmp_path / "public.nt"
    publish.publish(lambda: iter(lines + to_lines(res.statements())), str(out), res.rename)
    ds = dataset(out.read_text().splitlines(keepends=True))
    files = views.build(lambda q: [{str(k): str(v) for k, v in r.asdict().items() if v is not None} for r in ds.query(q)])
    a = files["attacks.json"]
    rows = [dict(zip(a["columns"], r)) for r in a["rows"]]
    assert {r["victim"] for r in rows if r["named"]} == {"Example Hospital", "Muster Bau GmbH"}
    anon = [r for r in rows if not r["named"]]
    assert anon and all(r["victim"] is None and "/anon/" in r["id"] for r in anon)
    assert "sector/healthcare" in {r["sector"] for r in anon}
    assert "onion" not in json.dumps(files).lower()  # neither leak-site addresses nor an anonymous name
    assert "acme" not in json.dumps(files).lower()
