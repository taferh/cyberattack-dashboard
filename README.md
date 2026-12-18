# cyberattack-dashboard
A dashboard of reported cyberattacks, built on a knowledge graph (STIX 2.1 plus an extension, stored as
RDF 1.2) and compared against AI alone and a database alone. Decisions are in `docs/adr/`, terms in
`CONTEXT.md`.

## Layout

- `ontology/cyber.ttl`: the ontology and its controlled vocabularies (SKOS)
- `shapes/cyber-shapes.ttl`: SHACL shapes checked before indexing
- `src/cyberkg/`: IRI minting, the claim model, the N-Triples 1.2 reader/writer, converters
- `tests/`: tests on small hand-written fixtures

## Use

```sh
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m cyberkg convert kev known_exploited_vulnerabilities.json --out data/out/kev.nt
.venv/bin/python -m cyberkg validate data/out/*.nt
.venv/bin/python -m cyberkg nquads data/out/*.nt --out data/out/graph.nq   # for QLever
.venv/bin/python -m pytest
```

Converters: `attack-stix` (MITRE ATT&CK bundle), `misp-threat-actor` (MISP galaxy), `kev` (CISA KEV),
`leaksite` (leak-site tracker listings; graded `claimed`, links to leak sites are never stored).
