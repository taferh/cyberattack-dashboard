"""SHACL validation of RDF 1.2 files before indexing (ADR 0016, ADR 0019).

pySHACL works on RDF 1.1, so the data graph is built from the asserted statements and each claim's
provenance; the rdf:reifies links themselves are checked by the reader (every reified statement
must be asserted).
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pyshacl
from rdflib import Graph
from rdflib import Literal as RLiteral
from rdflib import URIRef

from . import ns
from .model import IRI, Literal
from .rdf12 import TripleTerm, read_ntriples12, to_nquads

ROOT = Path(__file__).resolve().parents[2]
ONTOLOGY = ROOT / "ontology" / "cyber.ttl"
SHAPES = ROOT / "shapes" / "cyber-shapes.ttl"


def _r(t):
    if isinstance(t, IRI):
        return URIRef(t.value)
    if isinstance(t, Literal):
        return RLiteral(t.value, datatype=URIRef(t.datatype) if t.datatype else None, lang=t.lang)
    raise TypeError(t)


def data_graph(lines: Iterable[str]) -> Graph:
    lines = list(lines)
    to_nquads(lines, _Null())  # raises if a reified statement is not asserted
    g = Graph()
    for s, p, o in read_ntriples12(lines):
        if p.value == ns.RDF_REIFIES or isinstance(o, TripleTerm):
            continue
        g.add((_r(s), _r(p), _r(o)))
    return g


class _Null:
    def write(self, _: str) -> None:
        pass


def validate(lines: Iterable[str]) -> tuple[bool, str]:
    g = data_graph(lines)
    g.parse(ONTOLOGY)
    shapes = Graph().parse(SHAPES)
    conforms, _, text = pyshacl.validate(g, shacl_graph=shapes, advanced=True, inference="none")
    return bool(conforms), text
