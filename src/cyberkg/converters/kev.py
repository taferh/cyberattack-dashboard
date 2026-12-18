"""CISA Known Exploited Vulnerabilities → vulnerabilities, products and exploitation dates.

A government agency states these, so the claims are graded 'confirmed' (ADR 0006).
"""

from __future__ import annotations

import re
from typing import Any

from .. import ns
from ..model import IRI, Batch, Claim, Literal, date_lit, lit
from ..sources import CISA_KEV

EXTRACTOR = "converter:kev@0.1"
_CVE = re.compile(r"^CVE-\d{4}-\d{4,}$")


def convert(catalogue: dict[str, Any], retrieved: str | None = None) -> Batch:
    if "vulnerabilities" not in catalogue:
        raise ValueError("expected the KEV catalogue JSON with 'vulnerabilities'")
    src = CISA_KEV
    batch = Batch()
    src.describe(batch)

    for v in catalogue["vulnerabilities"]:
        cve = (v.get("cveID") or "").strip().upper()
        if not _CVE.match(cve):
            continue
        vi = IRI(ns.vulnerability_iri(cve))
        batch.typed(vi, "Vulnerability")
        batch.state(vi, ns.cy("cveId"), Literal(cve))
        if v.get("vulnerabilityName"):
            batch.label(vi, v["vulnerabilityName"])

        def claim(p: str, o) -> None:
            batch.claim(Claim(vi, IRI(ns.cy(p)), o, src.iri, "confirmed", EXTRACTOR,
                              speaker="government", record=cve, retrieved=retrieved))

        if v.get("dateAdded"):
            claim("knownExploitedSince", date_lit(v["dateAdded"]))
        use = (v.get("knownRansomwareCampaignUse") or "").strip().lower()
        if use == "known":
            claim("usedInRansomware", lit(True))
        vendor, product = (v.get("vendorProject") or "").strip(), (v.get("product") or "").strip()
        if vendor and product:
            pi = IRI(ns.product_iri(vendor, product))
            batch.typed(pi, "Product")
            batch.label(pi, product)
            batch.state(pi, ns.cy("vendor"), Literal(vendor))
            claim("affectsProduct", pi)
    return batch
