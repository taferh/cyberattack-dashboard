"""Converters for structured sources. No language model is used here (ADR 0012)."""

from . import attack_stix, hhs_breach, kev, leaksite, misp_galaxy

CONVERTERS = {
    "attack-stix": attack_stix.convert,
    "misp-threat-actor": misp_galaxy.convert,
    "kev": kev.convert,
    "leaksite": leaksite.convert,
    "hhs-breach": hhs_breach.convert,
}
