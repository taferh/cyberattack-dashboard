# 0018: Setup 3 navigates the graph agentically (ARK / Prospector family)

- Status: accepted in principle (which method, and which tools, still open)
- Date: 2026-12-18

## Context

ADR 0016 assumed setup 3 (graph plus AI, ADR 0014) would answer questions by having an LLM write SPARQL,
which LLMs do less reliably than Cypher. The operator asked to use ARK / Prospector instead, to improve
how the agent navigates the RDF graph.

- **ARK** (Adaptive Retriever of Knowledge; Polonuer et al., arXiv 2601.13969, ACL 2026): a training-free agent
  with two tools, global lexical (BM25) search over node descriptions and one-hop neighbourhood exploration.
  It chooses broad search for text-heavy questions and local exploration for relation-heavy ones.
  Its stated weakness is vocabulary mismatch, such as paraphrases and domain-specific aliases.
  Its tool-use policy can be distilled into a smaller model.
- **Prospector** (lamm-mit, arXiv 2610.37121): a compact LLM trained as a graph-traversal policy over a large,
  schema-less graph with free-text relations, reached through three tools, one call at a time.

Neither writes SPARQL; both retrieve by walking the graph.

## Decision

Setup 3 answers questions with an agent that navigates the knowledge graph through tools, following the
ARK / Prospector approach, rather than relying only on generated SPARQL.

## Consequences

- Graph navigation retrieves facts but does not count or aggregate; trend and count questions still need a query tool.
- The ontology's alias and rebrand records can be indexed into node descriptions, which targets ARK's stated
  vocabulary-mismatch weakness. This is itself evidence for the blog thesis.
- Navigation tools must expose each fact's evidence grade and whether it is inferred, so the agent does not
  cite an inferred or claimed fact as confirmed.
