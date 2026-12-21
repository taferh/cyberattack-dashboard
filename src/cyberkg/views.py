"""The prepared views: the public graph exported as small JSON files for the dashboard (ADR 0024).

    python -m cyberkg views --endpoint http://localhost:7002 --out site/data

Runs fixed queries against the publication-filtered graph only, so nothing the dashboard shows can name an
anonymous victim. One row per attack, with its facts and how well each is supported; the page filters and
counts in the browser, so every chart and table agrees with the same filters.

Files:
- attacks.json   one row per attack (columns listed in the file), plus `dict`: labels of the IRIs used
- campaigns.json proposed campaigns (inferred; never reported facts) with their attacks and the rule
- entities.json  what reference sources say about the groups, techniques and vulnerabilities the attacks use:
                 group aliases, suspected state and ATT&CK techniques; technique tactics; CVE products, vendors
                 and KEV dates. The explorer (site/explore.js) navigates attacks and these links together
- meta.json      when it was made, counts, and which fields are known for how many attacks
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import ns, tools
from .checks import PREFIXES

GRADES = ["confirmed", "attributed", "claimed", "speculative", "inferred"]
P = PREFIXES + "PREFIX schema: <https://schema.org/>\n"

ATTACKS = P + """
SELECT ?a ?date ?listed ?disclosed ?discovered ?v ?vname ?vmention ?sector ?country ?size ?logo
       ?records ?down ?ransom ?paid ?agents ?human ?directed WHERE {
  ?a a cy:Attack .
  OPTIONAL { ?a cy:attackDate ?date } OPTIONAL { ?a cy:listedDate ?listed }
  OPTIONAL { ?a cy:disclosureDate ?disclosed } OPTIONAL { ?a cy:discoveryDate ?discovered }
  OPTIONAL { ?a cy:victim ?v .
    OPTIONAL { ?v rdfs:label ?vname } OPTIONAL { ?v cy:nameMentioned ?vmention } OPTIONAL { ?v cy:sector ?sector } OPTIONAL { ?v cy:country ?country }
    OPTIONAL { ?v cy:sizeBand ?size } OPTIONAL { ?v schema:logo ?logo } }
  OPTIONAL { ?a cy:recordsLeaked ?records } OPTIONAL { ?a cy:downtimeDays ?down }
  OPTIONAL { ?a cy:ransomDemandedUSD ?ransom } OPTIONAL { ?a cy:ransomPaidUSD ?paid }
  OPTIONAL { ?a cy:aiAgentCount ?agents } OPTIONAL { ?a cy:humanRole ?human } OPTIONAL { ?a cy:directedBy ?directed }
}"""

MULTI = {  # column → predicate, one query each: attacks have several of these
    "types": "cy:attackType", "groups": "cy:attackedBy", "techniques": "cy:usedTechnique",
    "vulns": "cy:exploits", "campaigns": "cy:partOf", "entry": "cy:entryPoint", "swarm": "cy:swarmSign",
}

GRADE_OF = {  # column → the fact whose best grade is kept
    "victim_grade": "cy:victim", "group_grade": "cy:attackedBy", "ai_grade": "cy:aiAgentCount",
}

SOURCES = P + """
SELECT ?a (COUNT(DISTINCT ?src) AS ?n) WHERE { ?a a cy:Attack . GRAPH ?c { ?a ?p ?o } ?c cy:source ?src } GROUP BY ?a"""

SOURCE_KINDS = P + """
SELECT DISTINCT ?a ?kind WHERE { ?a a cy:Attack . GRAPH ?c { ?a ?p ?o } ?c cy:source ?src . ?src cy:sourceKind ?kind }"""

GROUPS = P + """
SELECT ?g ?name ?alias ?state WHERE { ?g a cy:AttackerGroup .
  OPTIONAL { ?g rdfs:label ?name } OPTIONAL { ?g cy:alias ?alias } OPTIONAL { ?g cy:suspectedState ?state } }"""
GROUP_TECHNIQUES = P + "SELECT DISTINCT ?g ?t WHERE { ?g a cy:AttackerGroup ; cy:usesTechnique ?t }"
TECHNIQUES = P + """
SELECT ?t ?name ?id ?tactic WHERE { ?t a cy:Technique .
  OPTIONAL { ?t rdfs:label ?name } OPTIONAL { ?t cy:mitreId ?id } OPTIONAL { ?t cy:tactic ?tactic } }"""
VULNS = P + """
SELECT ?v ?cve ?product ?vendor ?kev ?ransomware WHERE { ?v a cy:Vulnerability .
  OPTIONAL { ?v cy:cveId ?cve } OPTIONAL { ?v cy:knownExploitedSince ?kev } OPTIONAL { ?v cy:usedInRansomware ?ransomware }
  OPTIONAL { ?v cy:affectsProduct ?p . OPTIONAL { ?p rdfs:label ?product } OPTIONAL { ?p cy:vendor ?vendor } } }"""

LABELS = P + """
SELECT ?x ?name ?extra WHERE {
  { ?x a cy:AttackerGroup ; rdfs:label ?name }
  UNION { ?x a cy:Technique ; rdfs:label ?name OPTIONAL { ?x cy:mitreId ?extra } }
  UNION { ?x a cy:Vulnerability . OPTIONAL { ?x cy:cveId ?name } OPTIONAL { ?x cy:publishedDate ?extra } }
  UNION { ?x a skos:Concept ; skos:prefLabel ?name FILTER (LANG(?name) = "en") }
  UNION { ?x a cy:Campaign . OPTIONAL { ?x rdfs:label ?name } }
}"""

CAMPAIGNS = P + """
SELECT ?campaign ?name ?a ?grade ?rule WHERE {
  ?campaign a cy:Campaign . OPTIONAL { ?campaign rdfs:label ?name }
  GRAPH ?c { ?a cy:partOf ?campaign } ?c cy:evidenceGrade ?grade . OPTIONAL { ?c cy:rule ?rule }
}"""

COLUMNS = ["id", "date", "date_kind", "victim", "named", "sector", "country", "size", "logo", "disclosed",
           "records", "downtime_days", "ransom_usd", "ransom_paid_usd", "ai_agents", "human_role", "directed_by",
           *MULTI, *GRADE_OF, "sources", "source_kinds"]


def _short(iri: str | None) -> str | None:
    """A vocabulary IRI as `scheme/value` (sector/healthcare); other IRIs unchanged."""
    if iri is None:
        return None
    for base in (ns.VOCAB, ns.ID):
        if iri.startswith(base):
            return iri.removeprefix(base)
    return iri


def _num(x: str | None):
    if x is None:
        return None
    try:
        f = float(x)
    except ValueError:
        return None
    return int(f) if f.is_integer() else round(f, 2)


def display_name(names: list[str]) -> str | None:
    """The name to show: the most often given, preferring a real name to a bare domain (leak sites often
    give only the domain)."""
    if not names:
        return None
    counts: dict[str, int] = defaultdict(int)
    for n in names:
        counts[n] += 1
    return min(counts, key=lambda n: (_DOMAIN.match(n) is not None, -counts[n], len(n), n))


_DOMAIN = re.compile(r"^[\w-]+(\.[\w-]+)+$")


def best_grade(grades) -> str | None:
    ranks = [GRADES.index(g) for g in grades if g in GRADES]
    return GRADES[min(ranks)] if ranks else None


def build(execute: tools.Execute) -> dict[str, object]:
    rows: dict[str, dict] = {}
    names: dict[str, list[str]] = defaultdict(list)
    for r in execute(ATTACKS):
        a = r["a"]
        names[a] += [x for x in (r.get("vname"), r.get("vmention")) if x]
        if a in rows:  # several values of a single-valued field: keep the first, deterministically
            continue
        date, kind = (r.get("date"), "attack") if r.get("date") else \
                     (r.get("listed"), "listed") if r.get("listed") else \
                     (r.get("disclosed"), "disclosed") if r.get("disclosed") else (r.get("discovered"), "discovered")
        # publication (publish.py) already decided who is named: anonymous victims have /anon/ IRIs and no names
        named = "/anon/" not in (r.get("v") or "")
        rows[a] = {  # keyed by full IRI; the row's id is short (attack/..., prefix ns.ID)
            "id": _short(a), "date": (date or "")[:10] or None, "date_kind": kind if date else None,
            "victim": None, "named": named and bool(r.get("v")),
            "sector": _short(r.get("sector")), "country": r.get("country"), "size": _short(r.get("size")),
            "logo": r.get("logo") if named else None, "disclosed": (r.get("disclosed") or "")[:10] or None,
            "records": _num(r.get("records")), "downtime_days": _num(r.get("down")),
            "ransom_usd": _num(r.get("ransom")), "ransom_paid_usd": _num(r.get("paid")),
            "ai_agents": _short(r.get("agents")), "human_role": _short(r.get("human")),
            "directed_by": _short(r.get("directed")),
        }
    for a, row in rows.items():
        row["victim"] = display_name(names[a]) if row["named"] else None
        row["named"] = row["victim"] is not None
        if not row["named"]:
            row["logo"] = None
    for col, pred in MULTI.items():
        values: dict[str, set] = defaultdict(set)
        for r in execute(P + f"SELECT ?a ?x WHERE {{ ?a a cy:Attack ; {pred} ?x }}"):
            values[r["a"]].add(_short(r["x"]))
        for a, row in rows.items():
            row[col] = sorted(values.get(a, ()))
    for col, pred in GRADE_OF.items():
        grades: dict[str, set] = defaultdict(set)
        for r in execute(P + f"SELECT DISTINCT ?a ?g WHERE {{ ?a a cy:Attack . GRAPH ?c {{ ?a {pred} ?o }} "
                             f"?c cy:evidenceGrade ?g }}"):
            grades[r["a"]].add(r["g"].rsplit("/", 1)[-1])
        for a, row in rows.items():
            row[col] = best_grade(grades.get(a, ()))
    sources = {r["a"]: int(r["n"]) for r in execute(SOURCES)}
    for a, row in rows.items():
        row["sources"] = sources.get(a, 0)
    kinds: dict[str, set] = defaultdict(set)
    for r in execute(SOURCE_KINDS):
        kinds[r["a"]].add(_short(r["kind"]))
    for a, row in rows.items():
        row["source_kinds"] = sorted(kinds.get(a, ()))

    labels: dict[str, dict] = {}
    for r in execute(LABELS):
        key = _short(r["x"])
        e = labels.setdefault(key, {})
        if r.get("name") and "name" not in e:
            e["name"] = r["name"]
        if r.get("extra") and "extra" not in e:
            e["extra"] = r["extra"][:10] if r["extra"][:4].isdigit() else r["extra"]
    used = {v for row in rows.values() for c in (*MULTI, "sector", "size", "ai_agents", "human_role", "directed_by", "source_kinds")
            for v in (row[c] if isinstance(row[c], list) else [row[c]]) if v}

    camps: dict[str, dict] = {}
    for r in execute(CAMPAIGNS):
        c = camps.setdefault(r["campaign"], {"id": r["campaign"], "name": r.get("name"), "attacks": set(),
                                             "grades": set(), "rules": set()})
        c["attacks"].add(r["a"])
        c["grades"].add(r["grade"].rsplit("/", 1)[-1])
        if r.get("rule"):
            c["rules"].add(r["rule"])
    campaigns = [{"id": _short(c["id"]), "name": c["name"], "attacks": sorted(_short(a) for a in c["attacks"]), "grade": best_grade(c["grades"]),
                  "rules": sorted(c["rules"])} for c in sorted(camps.values(), key=lambda c: -len(c["attacks"]))]

    ordered = sorted(rows.values(), key=lambda r: (r["date"] or "", r["id"]), reverse=True)
    known = {c: sum(1 for r in ordered if r[c] not in (None, [], False)) for c in COLUMNS if c not in ("id", "named")}
    meta = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "attacks": len(ordered), "named_victims": sum(r["named"] for r in ordered),
        "first_date": min((r["date"] for r in ordered if r["date"]), default=None),
        "last_date": max((r["date"] for r in ordered if r["date"]), default=None),
        "known": known, "campaigns": len(campaigns), "grades": GRADES, "id_base": ns.ID, "vocab_base": ns.VOCAB,
    }
    return {
        "attacks.json": {**encode(ordered), "dict": {k: v for k, v in sorted(labels.items()) if k in used}},
        "campaigns.json": campaigns,
        "entities.json": entities(execute, rows.values()),
        "meta.json": meta,
    }


def entities(execute: tools.Execute, rows) -> dict:
    """Reference facts about the groups and vulnerabilities the attacks use, and the techniques those groups
    are known for: small, so the explorer can follow these links without a SPARQL endpoint."""
    used_groups = {g for r in rows for g in r["groups"]}
    used_vulns = {v for r in rows for v in r["vulns"]}
    groups: dict[str, dict] = {}
    for r in execute(GROUPS):
        k = _short(r["g"])
        if k not in used_groups:
            continue
        g = groups.setdefault(k, {"name": None, "aliases": set(), "state": None, "techniques": set()})
        g["name"] = g["name"] or r.get("name")
        if r.get("alias"):
            g["aliases"].add(r["alias"])
        g["state"] = g["state"] or r.get("state")
    for r in execute(GROUP_TECHNIQUES):
        k = _short(r["g"])
        if k in groups:
            groups[k]["techniques"].add(_short(r["t"]))
    wanted = {t for r in rows for t in r["techniques"]} | {t for g in groups.values() for t in g["techniques"]}
    techniques: dict[str, dict] = {}
    for r in execute(TECHNIQUES):
        k = _short(r["t"])
        if k not in wanted:
            continue
        t = techniques.setdefault(k, {"name": None, "id": None, "tactics": set()})
        t["name"] = t["name"] or r.get("name")
        t["id"] = t["id"] or r.get("id")
        if r.get("tactic"):
            t["tactics"].add(r["tactic"])
    vulns: dict[str, dict] = {}
    for r in execute(VULNS):
        k = _short(r["v"])
        if k not in used_vulns:
            continue
        v = vulns.setdefault(k, {"cve": None, "product": None, "vendor": None, "kev": None, "ransomware": None})
        for f, col in (("cve", "cve"), ("product", "product"), ("vendor", "vendor"), ("kev", "kev")):
            v[f] = v[f] or (r.get(col) or "")[:10 if f == "kev" else None] or None
        if r.get("ransomware") is not None:
            v["ransomware"] = r["ransomware"] in ("true", "1")

    def plain(d):
        return {k: (sorted(v) if isinstance(v, set) else v) for k, v in d.items() if v not in (None, set(), "")}
    return {"groups": {k: plain(v) for k, v in sorted(groups.items())},
            "techniques": {k: plain(v) for k, v in sorted(techniques.items())},
            "vulns": {k: plain(v) for k, v in sorted(vulns.items())}}


def encode(rows: list[dict]) -> dict:
    """Column by column, so a value repeated in thousands of rows is written once (format 2):
      {"c": value}                       every row has this value;
      {"v": [values], "i": [indexes]}    a column with few distinct values: each row's index into the values;
      {"a": [values], "prefix": text}    any other column, with a prefix all its values share left out.
    About a fifth of the row-by-row size for 40,000 attacks. `decode` (and site/app.js) read it back."""
    cols = {}
    for c in COLUMNS:
        vals = [r[c] for r in rows]
        keys = [json.dumps(v, sort_keys=True) for v in vals]
        distinct = list(dict.fromkeys(keys))
        if len(distinct) <= 1:
            cols[c] = {"c": vals[0] if vals else None}
        elif len(distinct) <= max(16, len(vals) // 4):
            index = {k: i for i, k in enumerate(distinct)}
            cols[c] = {"v": [json.loads(k) for k in distinct], "i": [index[k] for k in keys]}
        else:
            strs = [v for v in vals if isinstance(v, str)]
            prefix = os.path.commonprefix(strs) if len(strs) == len(vals) else ""
            cols[c] = {"a": [v[len(prefix):] for v in vals] if prefix else vals, **({"prefix": prefix} if prefix else {})}
    return {"format": 2, "n": len(rows), "columns": cols}


def decode(attacks: dict) -> list[dict]:
    n, out = attacks["n"], {}
    for c, e in attacks["columns"].items():
        if "c" in e:
            out[c] = [e["c"]] * n
        elif "v" in e:
            out[c] = [e["v"][i] for i in e["i"]]
        else:
            out[c] = [e.get("prefix", "") + v for v in e["a"]] if e.get("prefix") else e["a"]
    return [{c: out[c][k] for c in out} for k in range(n)]


def write(files: dict[str, object], out: Path) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for name, data in files.items():
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        (out / name).write_text(text, encoding="utf-8")
        sizes[name] = len(text)
    return sizes
