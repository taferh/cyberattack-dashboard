# 0016: RDF 1.2 triple store, with claims as reifiers

- Status: accepted (the specific store is still open)
- Date: 2026-12-18

## Context

Setup 3 (graph plus AI, ADR 0014) answers questions by having an LLM write queries against the knowledge graph.
A property graph (Cypher) was proposed because LLMs write Cypher more reliably. The operator chose RDF,
which is the native form for a formal ontology and allows reasoning over it.

## Decision

- The knowledge graph is stored as RDF and queried with SPARQL.
- STIX 2.1 and the project extension (ADR 0015) are expressed as an OWL ontology, with SHACL shapes to validate data on load.
- Claims use RDF 1.2 reification: each claimed statement is a triple term, and the claim is its reifier,
  carrying the source, quoted passage, evidence grade, and model and prompt version. For example, in Turtle 1.2:
  `:attack42 :directedBy :unsanctionedAgents ~ :claim917 {| :source :report88 ; :quote "..." ; :evidenceGrade :confirmed |} .`

## Consequences

- The store must support RDF 1.2 triple terms and SPARQL 1.2. RDF 1.2 is recent; support must be checked before choosing a store.
- LLMs write SPARQL less reliably than Cypher. To keep the comparison fair, setup 3 gets the ontology schema,
  example queries and a validate-and-retry step for failed queries; failed queries are reported in the results.
- Dashboard and visual-exploration tooling is thinner than for property graphs and may need more custom work.
