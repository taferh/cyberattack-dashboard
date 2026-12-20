# cyberattack-dashboard

A dashboard of reported cyberattacks, built on a knowledge graph (STIX 2.1 plus an extension, stored as
RDF 1.2) and compared against AI alone and a database alone. Decisions are in `docs/adr/`, terms in
`CONTEXT.md`.

## Layout

- `ontology/cyber.ttl`: the ontology and its controlled vocabularies (SKOS)
- `shapes/cyber-shapes.ttl`: SHACL shapes checked before indexing
- `src/cyberkg/`: IRI minting, the claim model, the N-Triples 1.2 reader/writer, converters
- `tests/`: tests on small hand-written fixtures and synthetic data
- `scripts/qlever.sh`: build and serve a QLever index (docker or podman)
- `bench/`: the 1M-claim QLever test; results in `docs/bench/`
- `eval/questions.json`: the 20 test questions; `docs/comparison.md` says how the three setups are run and scored
- `site/`: the dashboard (static; `views.py` exports its data) and the methods page
- `space/`: the public Hugging Face Space (SPARQL, views, live agent); `docs/deploy.md` for it, Pages and the weekly job

## Use

```sh
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m cyberkg convert kev known_exploited_vulnerabilities.json --out data/out/kev.nt
.venv/bin/python -m cyberkg validate data/out/*.nt              # SHACL; add --sample N for large graphs
.venv/bin/python -m cyberkg nquads data/out/*.nt --out data/out/graph.nq   # for QLever
scripts/qlever.sh index data/out graph data/out/graph.nq && QLEVER_TOKEN=secret scripts/qlever.sh serve data/out graph
.venv/bin/python -m cyberkg check --endpoint http://localhost:7001   # whole-graph SPARQL checks
.venv/bin/python -m pytest
```

Converters: `attack-stix` (MITRE ATT&CK bundle), `misp-threat-actor` (MISP galaxy), `kev` (CISA KEV),
`leaksite` (leak-site tracker listings; graded `claimed`, links to leak sites are never stored).
