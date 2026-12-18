"""The graph tools of setup 3 (ADR 0018): search, neighbours, count.

Each tool builds SPARQL for the QLever layout (ADR 0020) and runs it through `execute(query) -> rows`,
so the same code runs on QLever (`checks.sparql_endpoint`) and, in tests, on rdflib.

- `search(words)`: nodes whose label, alias or mentioned name contains the words, ranked by BM25.
- `neighbours(node, type, query)`: one step out and in, each fact with its claims' grades, speakers,
  quotes and sources. `type` keeps neighbours of one class (filtered in the store); `query` ranks the
  neighbourhood by BM25 of the words against each neighbour's label and aliases.
- `count(name, **params)`: fixed, parameterised aggregate queries, shared with setup 2.

Counts deduplicate with COUNT(DISTINCT ...), since a fact stated by several sources sits in several
claim graphs (ADR 0020).
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable

from . import ns
from .checks import PREFIXES

Execute = Callable[[str], list[dict[str, str]]]

NAME_PROPS = ("rdfs:label", "cy:alias", "cy:nameMentioned")
CLASSES = {"Attack", "Campaign", "AttackerGroup", "Technique", "Vulnerability", "Product", "Organisation", "Source"}

_WORD = re.compile(r"[\w.-]+", re.U)


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text) if len(w) > 1]


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _regex_any(ws: list[str]) -> str:
    return "|".join(re.escape(w).replace("\\", "\\\\") for w in ws)


def bm25(query: list[str], docs: dict[str, str], k1: float = 1.2, b: float = 0.75) -> list[tuple[str, float]]:
    """Rank documents (id → text) by BM25 against the query words."""
    toks = {d: words(t) for d, t in docs.items()}
    if not toks:
        return []
    avg = sum(len(t) for t in toks.values()) / len(toks) or 1
    df = Counter(w for t in toks.values() for w in set(t))
    n = len(toks)
    out = []
    for d, t in toks.items():
        tf = Counter(t)
        s = 0.0
        for w in set(query):
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avg))
        if s > 0:
            out.append((d, s))
    return sorted(out, key=lambda x: (-x[1], x[0]))


# ---------------------------------------------------------------- search

def search_query(text: str, type_: str | None = None, limit: int = 500) -> str:
    ws = words(text)
    if not ws:
        raise ValueError("search needs at least one word")
    names = " UNION ".join(f"{{ ?node {p} ?name }}" for p in NAME_PROPS)
    typ = f"?node a cy:{type_} ." if type_ else ""
    return PREFIXES + f"""SELECT DISTINCT ?node ?name ?type WHERE {{
  {names}
  FILTER (REGEX(STR(?name), "{_regex_any(ws)}", "i"))
  {typ}
  OPTIONAL {{ ?node a ?type . FILTER (STRSTARTS(STR(?type), "{ns.CY}")) }}
}} LIMIT {limit}"""


def search(execute: Execute, text: str, type_: str | None = None, top: int = 10) -> list[dict]:
    rows = execute(search_query(text, type_))
    names: dict[str, list[str]] = defaultdict(list)
    types: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        names[r["node"]].append(r["name"])
        if r.get("type"):
            types[r["node"]].add(r["type"].removeprefix(ns.CY))
    ranked = bm25(words(text), {n: " ".join(dict.fromkeys(v)) for n, v in names.items()})
    return [{"node": n, "names": list(dict.fromkeys(names[n])), "types": sorted(types[n]), "score": round(s, 3)}
            for n, s in ranked[:top]]


# ---------------------------------------------------------------- neighbours

def neighbours_query(node: str, type_: str | None = None, query: str | None = None,
                     limit: int = 5000) -> str:
    if type_ and type_ not in CLASSES:
        raise ValueError(f"unknown class {type_!r}")
    typ = f"?n a cy:{type_} ." if type_ else ""
    flt = ""
    if query:
        ws = words(query)
        names = " UNION ".join(f"{{ ?n {p} ?nm }}" for p in NAME_PROPS)
        flt = f'FILTER EXISTS {{ {names} FILTER (REGEX(STR(?nm), "{_regex_any(ws)}", "i")) }}'
    return PREFIXES + f"""SELECT ?dir ?p ?n ?claim ?grade ?speaker ?quote ?source WHERE {{
  {{ GRAPH ?claim {{ <{node}> ?p ?n }} BIND ("out" AS ?dir) }}
  UNION
  {{ GRAPH ?claim {{ ?n ?p <{node}> }} BIND ("in" AS ?dir) }}
  ?claim cy:evidenceGrade ?grade ; cy:source ?source .
  OPTIONAL {{ ?claim cy:speaker ?speaker }}
  OPTIONAL {{ ?claim cy:quote ?quote }}
  {typ}
  {flt}
}} LIMIT {limit}"""


def labels_query(nodes: list[str]) -> str:
    values = " ".join(f"<{n}>" for n in nodes)
    names = " UNION ".join(f"{{ ?n {p} ?name }}" for p in NAME_PROPS)
    return PREFIXES + f"SELECT ?n ?name WHERE {{ VALUES ?n {{ {values} }} {names} }}"


def neighbours(execute: Execute, node: str, type_: str | None = None, query: str | None = None,
               top: int = 25) -> list[dict]:
    """Facts one step from `node`, grouped per fact with all its claims; ranked by `query` if given."""
    rows = execute(neighbours_query(node, type_, query))
    facts: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        facts[(r["dir"], r["p"], r["n"])].append(
            {"grade": r["grade"].rsplit("/", 1)[-1], "speaker": (r.get("speaker") or "").rsplit("/", 1)[-1],
             "quote": r.get("quote"), "source": r["source"], "claim": r["claim"]})
    iris = sorted({n for (_, _, n) in facts if n.startswith("http")})
    names: dict[str, list[str]] = defaultdict(list)
    for i in range(0, len(iris), 500):
        for r in execute(labels_query(iris[i:i + 500])):
            names[r["n"]].append(r["name"])
    order = list(facts)
    if query:
        ranked = dict(bm25(words(query), {f"{k[0]} {k[1]} {k[2]}": " ".join(names.get(k[2], [k[2]])) for k in facts}))
        order = sorted(facts, key=lambda k: -ranked.get(f"{k[0]} {k[1]} {k[2]}", 0))
    else:  # most-supported facts first
        order = sorted(facts, key=lambda k: (-len(facts[k]), k))
    return [{"direction": d, "predicate": p.removeprefix(ns.CY), "node": n,
             "names": list(dict.fromkeys(names.get(n, []))), "claims": facts[(d, p, n)]}
            for d, p, n in order[:top]]


# ---------------------------------------------------------------- count

def _years(f: int | None, t: int | None) -> str:
    out = []
    if f:
        out.append(f"YEAR(?date) >= {int(f)}")
    if t:
        out.append(f"YEAR(?date) <= {int(t)}")
    return f"FILTER ({' && '.join(out)})" if out else ""


def _grade_filter(min_grade: str | None) -> str:
    order = ["confirmed", "attributed", "claimed", "speculative", "inferred"]
    if not min_grade:
        return ""
    ok = ", ".join(f"grade:{g}" for g in order[: order.index(min_grade) + 1])
    return f"""FILTER EXISTS {{ GRAPH ?vc {{ ?a cy:victim ?v }} ?vc cy:evidenceGrade ?vg FILTER (?vg IN ({ok})) }}"""


COUNTS: dict[str, Callable[..., str]] = {
    "attacks_per_year": lambda from_year=None, to_year=None, min_grade=None: f"""
SELECT ?year (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a a cy:Attack ; cy:attackDate ?date . {_years(from_year, to_year)} {_grade_filter(min_grade)}
  BIND (YEAR(?date) AS ?year)
}} GROUP BY ?year ORDER BY ?year""",
    "attacks_per_sector": lambda from_year=None, to_year=None, min_grade=None: f"""
SELECT ?sector (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a a cy:Attack ; cy:victim ?v ; cy:attackDate ?date . ?v cy:sector ?sector .
  {_years(from_year, to_year)} {_grade_filter(min_grade)}
}} GROUP BY ?sector ORDER BY DESC(?attacks)""",
    "top_groups": lambda from_year=None, to_year=None, sector=None, limit=10: f"""
SELECT ?group (SAMPLE(?label) AS ?name) (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a a cy:Attack ; cy:attackedBy ?group ; cy:attackDate ?date . OPTIONAL {{ ?group rdfs:label ?label }}
  {f"?a cy:victim ?v . ?v cy:sector <{ns.vocab('sector', sector)}> ." if sector else ""}
  {_years(from_year, to_year)}
}} GROUP BY ?group ORDER BY DESC(?attacks) LIMIT {int(limit)}""",
    "group_techniques": lambda group, limit=15: f"""
SELECT ?technique (SAMPLE(?label) AS ?name) (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a cy:attackedBy <{group}> ; cy:usedTechnique ?technique . OPTIONAL {{ ?technique rdfs:label ?label }}
}} GROUP BY ?technique ORDER BY DESC(?attacks) LIMIT {int(limit)}""",
    "attacks_per_type": lambda from_year=None, to_year=None: f"""
SELECT ?type (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a cy:attackType ?type ; cy:attackDate ?date . {_years(from_year, to_year)}
}} GROUP BY ?type ORDER BY DESC(?attacks)""",
    "attacks_per_country": lambda from_year=None, to_year=None, limit=20: f"""
SELECT ?country (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a cy:victim ?v ; cy:attackDate ?date . ?v cy:country ?country . {_years(from_year, to_year)}
}} GROUP BY ?country ORDER BY DESC(?attacks) LIMIT {int(limit)}""",
    "vulnerability_attacks": lambda limit=15: f"""
SELECT ?vuln (SAMPLE(?cve) AS ?id) (COUNT(DISTINCT ?a) AS ?attacks) WHERE {{
  ?a cy:exploits ?vuln . OPTIONAL {{ ?vuln cy:cveId ?cve }}
}} GROUP BY ?vuln ORDER BY DESC(?attacks) LIMIT {int(limit)}""",
}


def count_query(name: str, **params) -> str:
    if name not in COUNTS:
        raise ValueError(f"unknown count {name!r}; one of {sorted(COUNTS)}")
    return PREFIXES + COUNTS[name](**params)


def count(execute: Execute, name: str, **params) -> list[dict[str, str]]:
    return execute(count_query(name, **params))
