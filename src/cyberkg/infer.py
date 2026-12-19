"""Inferred facts (ADR 0017): rules kept in this repository, run as SPARQL on the loaded graph.

Each rule is a SELECT that returns the premises with the claims they come from; Python turns every
result into an inferred fact: its own claim, graded 'inferred', naming the rule and the claims it rests on.
The output is a normal N-Triples 1.2 file, loaded with the rest on the next rebuild.

Rules:
- `rollup-parent` (roll-up): an attack on an organisation with a parent also rolls up to the parent
  (cy:victimRollUp), so counts can be shown per parent. Never a second victim.
- `campaign-cve-group` (candidate link): attacks by the same group exploiting the same vulnerability,
  each within 30 days of the previous one, are proposed as one campaign. Shown as a proposal until a source or a
  reviewer confirms it.

Attacker identity is never inferred (ADR 0017). Group aliases are folded by the merge step (ADR 0011),
where every fold is recorded.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date

from . import ns
from .checks import PREFIXES
from .model import IRI, Batch, Claim
from .sources import Source

Execute = Callable[[str], list[dict[str, str]]]
CAMPAIGN_WINDOW_DAYS = 30
EXTRACTOR = "rules:infer@0.1"

RULES = Source("pipeline-rules", "Rules of the cyberattack-dashboard pipeline", "pipeline-rule",
               "https://github.com/taferh/cyberattack-dashboard/blob/main/src/cyberkg/infer.py", "code: see repository")

ROLLUP = PREFIXES + """SELECT ?a ?parent (SAMPLE(?c1) AS ?victimClaim) (SAMPLE(?c2) AS ?parentClaim) WHERE {
  GRAPH ?c1 { ?a cy:victim ?v }
  GRAPH ?c2 { ?v cy:parentOrganisation ?parent }
  ?c1 cy:evidenceGrade ?g1 . ?c2 cy:evidenceGrade ?g2 .
  FILTER (?g1 != grade:inferred && ?g2 != grade:inferred && ?parent != ?v)
} GROUP BY ?a ?parent"""

CAMPAIGN = PREFIXES + """SELECT ?group ?vuln ?a (MIN(?date) AS ?first) (SAMPLE(?cg) AS ?groupClaim)
       (SAMPLE(?cv) AS ?vulnClaim) (SAMPLE(?cveId) AS ?cve) (SAMPLE(?gl) AS ?groupLabel) WHERE {
  GRAPH ?cg { ?a cy:attackedBy ?group }
  GRAPH ?cv { ?a cy:exploits ?vuln }
  ?a cy:attackDate|cy:discoveryDate|cy:listedDate ?date .
  ?cg cy:evidenceGrade ?gg . ?cv cy:evidenceGrade ?gv .
  FILTER (?gg != grade:inferred && ?gv != grade:inferred)
  OPTIONAL { ?vuln cy:cveId ?cveId } OPTIONAL { ?group rdfs:label ?gl }
} GROUP BY ?group ?vuln ?a"""


def _d(text: str) -> date:
    return date.fromisoformat(text[:10])


def run(execute: Execute, retrieved: str | None = None) -> tuple[Batch, dict[str, int]]:
    b = Batch()
    RULES.describe(b)
    stats: dict[str, int] = defaultdict(int)

    def infer(s: IRI, p: str, o: IRI, rule: str, rests_on: list[str]) -> None:
        b.claim(Claim(s, IRI(ns.cy(p)), o, RULES.iri, "inferred", EXTRACTOR, record=f"rule:{rule}",
                      retrieved=retrieved, rule=rule, rests_on=tuple(sorted(set(rests_on)))))
        stats[rule] += 1

    for r in execute(ROLLUP):
        infer(IRI(r["a"]), "victimRollUp", IRI(r["parent"]), "rollup-parent", [r["victimClaim"], r["parentClaim"]])

    rows = execute(CAMPAIGN)
    by_pair: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by_pair[(r["group"], r["vuln"])].append(r)
    for (group, vuln), rs in sorted(by_pair.items()):
        rs.sort(key=lambda r: (r["first"], r["a"]))
        clusters: list[list[dict]] = []
        for r in rs:
            if clusters and (_d(r["first"]) - _d(clusters[-1][-1]["first"])).days <= CAMPAIGN_WINDOW_DAYS:
                clusters[-1].append(r)
            else:
                clusters.append([r])
        for cl in clusters:
            if len(cl) < 2:
                continue
            first = cl[0]
            camp = IRI(ns.ID + "campaign/" + ns.short_hash(group, vuln, first["a"]))
            b.typed(camp, "Campaign")
            label = f"Proposed campaign: {first.get('groupLabel') or 'one group'} exploiting {first.get('cve') or 'one vulnerability'}, from {first['first'][:7]}"
            b.label(camp, label)
            for r in cl:
                infer(IRI(r["a"]), "partOf", camp, "campaign-cve-group", [r["groupClaim"], r["vulnClaim"]])
            stats["campaigns proposed"] += 1
    return b, dict(stats)
