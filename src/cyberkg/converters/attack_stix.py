"""MITRE ATT&CK (STIX 2.1 bundle) → techniques, attacker groups with aliases, and 'uses' links.

Labels, types and identifiers are plain statements. Aliases and the techniques a group uses are
claims by MITRE, graded 'attributed' (a credible threat-intelligence source that gives reasons).
Revoked and deprecated objects are skipped.
"""

from __future__ import annotations

from typing import Any

from .. import ns
from ..model import IRI, Batch, Claim, Literal
from ..sources import MITRE_ATTACK

EXTRACTOR = "converter:attack-stix@0.1"


def _mitre_id(obj: dict) -> str | None:
    for ref in obj.get("external_references", []):
        if ref.get("source_name") == "mitre-attack" and ref.get("external_id"):
            return ref["external_id"]
    return None


def _live(obj: dict) -> bool:
    return not obj.get("revoked") and not obj.get("x_mitre_deprecated")


def convert(bundle: dict[str, Any], retrieved: str | None = None) -> Batch:
    if bundle.get("type") != "bundle":
        raise ValueError("expected a STIX 2.1 bundle")
    src = MITRE_ATTACK
    batch = Batch()
    src.describe(batch)
    by_stix_id: dict[str, IRI] = {}

    def claim(s: IRI, p: str, o, record: str) -> None:
        batch.claim(Claim(s, IRI(ns.cy(p)), o, src.iri, "attributed", EXTRACTOR,
                          speaker="threat-intel", record=record, retrieved=retrieved))

    objects = bundle.get("objects", [])
    for obj in objects:
        kind, mid = obj.get("type"), _mitre_id(obj)
        if not mid or not _live(obj):
            continue
        if kind == "attack-pattern":
            t = IRI(ns.technique_iri(mid))
            by_stix_id[obj["id"]] = t
            batch.typed(t, "Technique")
            batch.label(t, obj["name"])
            batch.state(t, ns.cy("mitreId"), Literal(mid))
            batch.state(t, ns.cy("stixId"), Literal(obj["id"]))
            for phase in obj.get("kill_chain_phases", []):
                if phase.get("kill_chain_name") == "mitre-attack":
                    batch.state(t, ns.cy("tactic"), Literal(phase["phase_name"]))
        elif kind == "intrusion-set":
            g = IRI(ns.mitre_group_iri(mid))
            by_stix_id[obj["id"]] = g
            batch.typed(g, "AttackerGroup")
            batch.label(g, obj["name"])
            batch.state(g, ns.cy("mitreId"), Literal(mid))
            batch.state(g, ns.cy("stixId"), Literal(obj["id"]))
            for alias in obj.get("aliases", []):
                if alias != obj["name"]:
                    claim(g, "alias", Literal(alias), mid)

    for obj in objects:
        if obj.get("type") != "relationship" or obj.get("relationship_type") != "uses" or not _live(obj):
            continue
        g, t = by_stix_id.get(obj.get("source_ref", "")), by_stix_id.get(obj.get("target_ref", ""))
        if g and t and g.value.startswith(ns.ID + "group/") and t.value.startswith(ns.ID + "technique/"):
            claim(g, "usesTechnique", t, obj["id"])
    return batch
