"""Command line.

  python -m cyberkg convert SOURCE INPUT.json --out data/x.nt [--tracker NAME] [--retrieved YYYY-MM-DD]
  python -m cyberkg validate FILE.nt [FILE.nt ...]
  python -m cyberkg nquads FILE.nt [FILE.nt ...] --out graph.nq

SOURCE is one of: attack-stix, misp-threat-actor, kev, leaksite.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .converters import CONVERTERS
from .rdf12 import to_nquads, write_ntriples12
from .validate import validate


def _lines(paths: list[str]):
    for p in paths:
        with open(p, encoding="utf-8") as f:
            yield from f


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cyberkg")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("convert", help="convert a structured source to RDF 1.2 (N-Triples 1.2)")
    c.add_argument("source", choices=sorted(CONVERTERS))
    c.add_argument("input")
    c.add_argument("--out", required=True)
    c.add_argument("--tracker", default="tracker", help="leak-site tracker name (leaksite only)")
    c.add_argument("--tracker-url", default=None)
    c.add_argument("--retrieved", default=date.today().isoformat())

    v = sub.add_parser("validate", help="check files against the SHACL shapes")
    v.add_argument("files", nargs="+")

    q = sub.add_parser("nquads", help="convert files to N-Quads, one named graph per claim, for QLever")
    q.add_argument("files", nargs="+")
    q.add_argument("--out", required=True)

    a = ap.parse_args(argv)

    if a.cmd == "convert":
        with open(a.input, encoding="utf-8") as f:
            data = json.load(f)
        kwargs = {"retrieved": a.retrieved}
        if a.source == "leaksite":
            kwargs.update(tracker=a.tracker, tracker_url=a.tracker_url)
        batch = CONVERTERS[a.source](data, **kwargs)
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as out:
            n = write_ntriples12(batch, out)
        extra = f", {batch.stats}" if hasattr(batch, "stats") else ""
        print(f"{a.out}: {len(batch.statements)} statements, {len(batch.claims)} claims, {n} lines{extra}")
        return 0

    if a.cmd == "validate":
        ok, report = validate(_lines(a.files))
        print(report)
        return 0 if ok else 1

    if a.cmd == "nquads":
        with open(a.out, "w", encoding="utf-8") as out:
            counts = to_nquads(_lines(a.files), out)
        print(f"{a.out}: {counts}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
