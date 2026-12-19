"""Command line.

  python -m cyberkg convert SOURCE INPUT.json --out data/x.nt [--tracker NAME] [--retrieved YYYY-MM-DD]
  python -m cyberkg validate FILE.nt [FILE.nt ...] [--sample N]   # SHACL; --sample for large graphs
  python -m cyberkg nquads FILE.nt [FILE.nt ...] --out graph.nq   # for QLever, ontology included
  python -m cyberkg check --endpoint http://localhost:7001        # whole-graph SPARQL checks
  python -m cyberkg discover --from 2026-12-18 --to 2026-12-19 --out candidates.jsonl   # GDELT
  python -m cyberkg run --work data --from 2026-12-12 --to 2026-12-19 [--config pipeline.json]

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
from . import checks
from .validate import ontology_nquads, sample_lines, validate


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
    v.add_argument("--sample", type=int, default=0, help="validate N random claim subjects, not everything")

    k = sub.add_parser("check", help="run the whole-graph SPARQL checks on an endpoint (QLever)")
    k.add_argument("--endpoint", required=True)
    k.add_argument("--limit", type=int, default=20)

    q = sub.add_parser("nquads", help="convert files to N-Quads, one named graph per claim, for QLever")
    q.add_argument("files", nargs="+")
    q.add_argument("--out", required=True)
    q.add_argument("--no-ontology", action="store_true", help="leave the ontology graph out")

    d = sub.add_parser("discover", help="find candidate news articles in GDELT")
    d.add_argument("--from", dest="start", required=True)
    d.add_argument("--to", dest="end", required=True)
    d.add_argument("--out", required=True)
    d.add_argument("--no-translation", action="store_true")

    r = sub.add_parser("run", help="one pipeline run: collect, extract, merge, load, infer, check, publish")
    r.add_argument("--work", required=True)
    r.add_argument("--from", dest="start", required=True)
    r.add_argument("--to", dest="end", required=True)
    r.add_argument("--config", help="JSON file overriding the default sources and settings")

    a = ap.parse_args(argv)

    if a.cmd == "discover":
        from . import discover
        cands = discover.discover(discover.parse_when(a.start), discover.parse_when(a.end),
                                  translation=not a.no_translation)
        with open(a.out, "w", encoding="utf-8") as f:
            n = discover.write_jsonl(cands, f)
        print(f"{a.out}: {n} candidates")
        return 0

    if a.cmd == "run":
        from .discover import parse_when
        from .pipeline import Run
        config = json.loads(Path(a.config).read_text()) if a.config else None
        report = Run(Path(a.work), parse_when(a.start), parse_when(a.end), config).run()
        print(json.dumps(report["steps"], indent=1, default=str)[:4000])
        return 0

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
        lines = sample_lines(lambda: _lines(a.files), a.sample) if a.sample else _lines(a.files)
        ok, report = validate(lines)
        print(report)
        return 0 if ok else 1

    if a.cmd == "nquads":
        with open(a.out, "w", encoding="utf-8") as out:
            counts = to_nquads(lambda: _lines(a.files), out)
            if not a.no_ontology:
                counts["ontology_quads"] = ontology_nquads(out)
        print(f"{a.out}: {counts}")
        return 0
    if a.cmd == "check":
        failed = 0
        for c, rows in checks.run(lambda q: checks.sparql_endpoint(a.endpoint, q), a.limit):
            print(f"{'FAIL' if rows else 'ok  '} {c.name}: {c.rule}" + (f" ({len(rows)}+ violations)" if rows else ""))
            for r in rows[:5]:
                print(f"       {r.get('focus')}  {r.get('detail', '')}")
            failed += bool(rows)
        return 1 if failed else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
