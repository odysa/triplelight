"""A lexical pre-registration on the five hash-pinned WDBench files.

This parser is specialized to the archived surface grammar. A runtime
optimizer must validate the AST independently and recheck active scope.
"""
import argparse
from collections import Counter
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import re

from bench.vldb.wdbench.prepare import FILES, REVISION, cases
from .path_pressure import Archive, classify
from .selection import digest, require, signature

IRI = rb"<[^<>\s]+>"
VARIABLE = rb"\?x[0-9]+"
TRIPLE = re.compile(rb"(\S+)\s+(\S+)\s+(\S+)(?:\s*\.\s*|$)")
STAR = rb"\("+IRI+rb"\)\*"
SEQUENCE = rb"\("+IRI+rb"/"+STAR+rb"\)"


@dataclass(frozen=True)
class Shape:
    reason: str
    kind: str = ""
    spokes: int = 0
    fixed: int = 0
    other: int = 0
    repeated: bool = False


def variable(term):
    return re.fullmatch(VARIABLE, term) is not None


def fixed(term):
    return re.fullmatch(IRI, term) is not None


def classify_text(text):
    if not text.startswith(b"SELECT * WHERE { ") or not text.endswith(b" }"):
        return Shape("wrapper")
    body = text.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }").strip()
    pos, parts = 0, []
    while match := TRIPLE.match(body, pos):
        parts.append(match.groups())
        pos = match.end()
    if pos != len(body) or not parts:
        return Shape("grammar")
    if not all(variable(t) or fixed(t) for a, _, b in parts for t in (a,b)):
        return Shape("term")

    center, expr, anchor = parts[-1]
    if not variable(center) or not fixed(anchor):
        return Shape("direction")
    sequence = bool(re.fullmatch(SEQUENCE, expr))
    if not sequence and not re.fullmatch(STAR, expr):
        return Shape("expression")
    if not all(fixed(p) for _, p, _ in parts[:-1]):
        return Shape("other_expression")
    # A final simple sequence contributes one extra triple after
    # lowering. Its path starts at a fresh existential object slot.
    if not 3 <= len(parts)-1+int(sequence) <= 16:
        return Shape("arity")
    links = [(a,b) for a, _, b in parts[:-1]]
    occurrences = Counter(t for pair in links for t in pair if variable(t))
    if any(a == b == center for a, b in links):
        return Shape("self")
    leaves = [b if a == center else a for a, b in links if center in (a,b)]
    if not leaves:
        return Shape("no_companion")
    if any(variable(v) and occurrences[v] != 1 for v in leaves):
        return Shape("not_star")
    passive = [pair for pair in links if center not in pair]
    if not passive:
        return Shape("connected")
    if any(not (variable(a) or variable(b)) for a,b in passive):
        return Shape("ground")
    if sequence:
        occurrences[center] += 1
    return Shape("candidate", "sequence" if sequence else "direct", len(leaves),
                 sum(map(fixed, leaves)), len(passive), max(occurrences.values()) > 1)


def syntax(source):
    data = Archive()
    static = data.read("crj-reference/static.json")["records"]
    population = cases(source, "full")
    require(set(static) == {c.key for c in population}, "wrong corpus")
    path = []
    for case in population:
        shape = classify_text(case.query)
        family = case.category in ("paths", "c2rpqs")
        fixed_star = static[case.key]["sites"] == ["star/fixed"]
        require(shape.reason != "candidate" or (family and fixed_star), "candidate outside cohort")
        if family:
            path.append((case, shape if fixed_star else Shape("not_static_anchor")))
    return path


def freeze(source):
    data = Archive()
    shapes = syntax(source)
    candidates = [(case, shape) for case, shape in shapes if shape.reason == "candidate"]
    rows, _, _ = classify(data)
    history = {mode: data.read(f"vldb-wave75/sweep7-{mode}.json")["modes"][mode]["outcomes"]
               for mode in ("ids", "http")}

    def old(arm, case):
        state = history[arm][case.key]
        return "typed" if isinstance(state, list) else state

    selected = [rows[c.key] for c, _ in candidates if c.key in rows]
    require(all(r["components"] > 1 and r["sites"] == ["star/fixed"] for r in selected),
            "different independent dependency graph")
    return dict(
        format="unary-component-syntax-v1", source=REVISION, inputs={k:v[1] for k,v in FILES.items()},
        full_digest=signature([(digest(c.query), asdict(s)) for c,s in shapes]),
        candidate_digest=signature(sorted(digest(c.query) for c,_ in candidates)),
        path_requests=len(shapes), exclusions=Counter(s.reason for _, s in shapes),
        candidates=len(candidates), family=Counter(c.category for c, _ in candidates),
        closure=Counter(s.kind for _, s in candidates),
        spokes=Counter(str(s.spokes) for _, s in candidates),
        constant_spokes=Counter(str(s.fixed) for _, s in candidates),
        independent_atoms=Counter(str(s.other) for _, s in candidates),
        repeated_bgp=sum(s.repeated for _, s in candidates),
        historical=Counter(old("ids", c)+"/"+old("http", c) for c,_ in candidates),
        pressure=Counter(r["case"] for r in selected),
        pressure_large_factor_zero_partner=sum(r["large_zero"] for r in selected),
        unresolved_closure=Counter(s.kind for c,s in candidates
                                   if c.key in rows and rows[c.key]["case"] == "unresolved"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(json.dumps(freeze(parser.parse_args().source), indent=2, sort_keys=True))
