"""RDF 1.2 files (the source of truth) and their conversion for QLever.

Files are N-Triples 1.2: one triple per line, readable by any RDF 1.2 tool. Each claim is written as

    <s> <p> <o> .                                   # the statement, asserted
    <claim> rdf:reifies <<( <s> <p> <o> )>> .       # the claim reifies it
    <claim> cy:source <source> .                    # ... and carries its provenance
    ...

Under RDF 1.2 a reified statement is not asserted by the reification alone, so the writer always
writes the asserted line too, and the reader refuses a file where it is missing (ADR 0016).

QLever has no RDF 1.2 (ADR 0019), so `to_nquads` puts each claimed statement in a named graph named
by its claim, the claim's provenance in a claims-metadata graph, and plain statements in an
entities graph (ADR 0020).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TextIO

from . import ns
from .model import IRI, Batch, Literal, Term


# ---------------------------------------------------------------- writing

def _escape(s: str) -> str:
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return "".join(out)


def term(t: Term) -> str:
    if isinstance(t, IRI):
        return f"<{t.value}>"
    s = f'"{_escape(t.value)}"'
    if t.lang:
        return f"{s}@{t.lang}"
    if t.datatype and t.datatype != ns.XSD + "string":
        return f"{s}^^<{t.datatype}>"
    return s


def write_ntriples12(batch: Batch, out: TextIO) -> int:
    """Write a batch as N-Triples 1.2. Returns the number of lines written."""
    n = 0
    for st in batch.statements:
        out.write(f"{term(st.s)} {term(st.p)} {term(st.o)} .\n")
        n += 1
    for c in batch.claims:
        triple = f"{term(c.s)} {term(c.p)} {term(c.o)}"
        out.write(f"{triple} .\n")
        ci = term(c.iri)
        out.write(f"{ci} <{ns.RDF_REIFIES}> <<( {triple} )>> .\n")
        n += 2
        for p, o in c.annotations():
            out.write(f"{ci} {term(p)} {term(o)} .\n")
            n += 1
    return n


# ---------------------------------------------------------------- reading

@dataclass(frozen=True)
class TripleTerm:
    s: Term
    p: IRI
    o: "Term | TripleTerm"


_TOKEN = re.compile(
    r"""\s*(?:
        (?P<iri><[^<>"{}|^`\\\s]*>)
      | (?P<lit>"(?:[^"\\]|\\.)*")(?:\^\^(?P<dt><[^>]*>)|@(?P<lang>[A-Za-z]+(?:-[A-Za-z0-9]+)*))?
      | (?P<open><<\()
      | (?P<close>\)>>)
      | (?P<bnode>_:[A-Za-z0-9_\-.]+)
      | (?P<dot>\.)
    )""",
    re.X,
)

_UNESCAPE = re.compile(r'\\(?:u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|(.))')
_SIMPLE = {"t": "\t", "n": "\n", "r": "\r", "b": "\b", "f": "\f", '"': '"', "'": "'", "\\": "\\"}


def _unescape(s: str) -> str:
    def rep(m: re.Match) -> str:
        if m.group(1):
            return chr(int(m.group(1), 16))
        if m.group(2):
            return chr(int(m.group(2), 16))
        return _SIMPLE[m.group(3)]

    return _UNESCAPE.sub(rep, s)


class ParseError(ValueError):
    pass


def _tokens(line: str, lineno: int) -> list[tuple[str, object]]:
    pos, toks = 0, []
    line = line.rstrip()
    while pos < len(line):
        m = _TOKEN.match(line, pos)
        if not m or m.end() == pos:
            raise ParseError(f"line {lineno}: cannot read at column {pos}: {line[pos:pos + 30]!r}")
        pos = m.end()
        if m.group("iri"):
            toks.append(("term", IRI(m.group("iri")[1:-1])))
        elif m.group("lit"):
            dt = m.group("dt")
            toks.append(("term", Literal(_unescape(m.group("lit")[1:-1]),
                                          dt[1:-1] if dt else None, m.group("lang"))))
        elif m.group("open"):
            toks.append(("open", None))
        elif m.group("close"):
            toks.append(("close", None))
        elif m.group("bnode"):
            raise ParseError(f"line {lineno}: blank nodes are not used in these files")
        elif m.group("dot"):
            toks.append(("dot", None))
    return toks


def _parse_term(toks: list, i: int, lineno: int):
    kind, val = toks[i]
    if kind == "term":
        return val, i + 1
    if kind == "open":
        s, i = _parse_term(toks, i + 1, lineno)
        p, i = _parse_term(toks, i, lineno)
        o, i = _parse_term(toks, i, lineno)
        if toks[i][0] != "close" or not isinstance(p, IRI):
            raise ParseError(f"line {lineno}: malformed triple term")
        return TripleTerm(s, p, o), i + 1
    raise ParseError(f"line {lineno}: unexpected token {kind}")


def read_ntriples12(lines: Iterable[str]) -> Iterator[tuple[Term, IRI, "Term | TripleTerm"]]:
    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        toks = _tokens(stripped, lineno)
        s, i = _parse_term(toks, 0, lineno)
        p, i = _parse_term(toks, i, lineno)
        o, i = _parse_term(toks, i, lineno)
        if i != len(toks) - 1 or toks[i][0] != "dot" or not isinstance(p, IRI):
            raise ParseError(f"line {lineno}: expected '<s> <p> <o> .'")
        yield s, p, o


# ---------------------------------------------------------------- conversion for QLever

def to_nquads(lines: Iterable[str], out: TextIO) -> dict[str, int]:
    """Convert N-Triples 1.2 to N-Quads with one named graph per claim (ADR 0020).

    Raises ParseError if a reified statement is not also asserted.
    """
    asserted: list[tuple] = []
    reifies: dict[tuple, list[IRI]] = defaultdict(list)
    meta: list[tuple] = []
    reifier_iris: set[str] = set()

    for s, p, o in read_ntriples12(lines):
        if p.value == ns.RDF_REIFIES:
            if not isinstance(o, TripleTerm) or not isinstance(s, IRI):
                raise ParseError("rdf:reifies must link a claim IRI to a triple term")
            reifies[(o.s, o.p, o.o)].append(s)
            reifier_iris.add(s.value)
        else:
            if isinstance(o, TripleTerm):
                raise ParseError("triple terms are only used with rdf:reifies")
            asserted.append((s, p, o))

    asserted_set = set(asserted)
    missing = [t for t in reifies if t not in asserted_set]
    if missing:
        s, p, o = missing[0]
        raise ParseError(f"{len(missing)} reified statement(s) are not asserted, e.g. {term(s)} {term(p)} {term(o)}")

    counts = {"claim_quads": 0, "meta_quads": 0, "entity_quads": 0, "claims": len(reifier_iris)}
    written: set[str] = set()
    for t in asserted:
        s, p, o = t
        if isinstance(s, IRI) and s.value in reifier_iris:
            line = f"{term(s)} {term(p)} {term(o)} <{ns.GRAPH_CLAIMS_META}> .\n"
            key = "meta_quads"
            lines_out = [line]
        elif t in reifies:
            lines_out = [f"{term(s)} {term(p)} {term(o)} {term(c)} .\n" for c in reifies[t]]
            key = "claim_quads"
        else:
            lines_out = [f"{term(s)} {term(p)} {term(o)} <{ns.GRAPH_ENTITIES}> .\n"]
            key = "entity_quads"
        for line in lines_out:
            if line not in written:
                written.add(line)
                out.write(line)
                counts[key] += 1
    return counts
