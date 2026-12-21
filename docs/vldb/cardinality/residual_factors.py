"""Independent sums for the four direct control failures. No WD graph or live answer reads."""
import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path

from . import acquire, fixtures, followup
from .capture import canonical
from audit_pack import require
from factor_scope import parse as parse_direct
from prepare import digest


class Relation:
    """Represent the two endpoint roles by RDF term identity, including object-only terms."""

    def __init__(self, graph):
        self.forward, self.backward = defaultdict(set), defaultdict(set)
        for s, p, o in graph:
            self.forward[p, s].add(o)
            self.backward[p, o].add(s)

    def out(self, p, s):
        return self.forward.get((p, s), set())

    def into(self, p, o):
        return self.backward.get((p, o), set())


def cycle(r):
    """Roll up the linking witnesses from either side of the four-cycle."""
    members = r.into("type", "A")
    total = boolean = other = 0
    for s in members:
        for t in members & r.out("link", s):
            ways = sum(len(r.out("value", t) & r.into("back", x)) for x in r.out("value", s))
            total += ways
            boolean += ways > 0
    for (p, y), incoming in r.forward.items():
        if p != "back":
            continue
        targets = members & r.into("value", y)
        for x in incoming:
            for s in members & r.into("value", x):
                other += len(targets & r.out("link", s))
    require(total == other, "cycle direction disagreement")
    return total, boolean


def square(r):
    """Both class roles can choose the same member. Their order is significant."""
    pairs = Counter()
    for s in r.into("type", "A"):
        pairs.update(product(r.out("left", s), r.out("right", s)))
    return sum(n * n for n in pairs.values()), sum(pairs.values())


def repeated(r):
    """On every successful right binding the repeated atom has exactly one extension."""
    total = wrongly_independent = 0
    for s in r.into("type", "A"):
        n = len(r.out("left", s)) * len(r.out("right", s)) * max(1, len(r.out("end", s)))
        choices = max(1, len(r.out("repeat", s)))
        total += n * choices
        wrongly_independent += n * choices**2
    return total, wrongly_independent


def optional_path(r):
    """Count mandatory rows once and add witness surplus at each ordered pair."""
    first, second = r.into("type", "A"), r.into("type", "B")
    total = direct = globally_optional = 0
    for s in first:
        weight = len(r.out("value", s))
        paths = [len(r.out("step", t) & r.into("back", s)) for t in second]
        total += weight * (len(second) + sum(paths) - sum(n > 0 for n in paths))
        direct += weight * sum(max(1, n) for n in paths)
        globally_optional += weight * max(bool(second), sum(paths))
    require(total == direct, "pairwise surplus disagreement")
    return total, globally_optional


FORMS = (
    (cycle,
     [("?s", "value", "?x"), ("?t", "value", "?y"), ("?s", "link", "?t"),
      ("?s", "type", "A"), ("?t", "type", "A"), ("?y", "back", "?x")], []),
    (repeated,
     [("?s", "type", "A"), ("?s", "left", "?x"), ("?s", "right", "?y")],
     [[("?s", "repeat", "?z")], [("?s", "repeat", "?z")], [("?s", "end", "?w")]]),
    (square,
     [("?s", "type", "A"), ("?t", "type", "A"), ("?s", "left", "?x"), ("?t", "left", "?x"),
      ("?s", "right", "?y"), ("?t", "right", "?y")], []),
    (optional_path,
     [("?s", "type", "A"), ("?t", "type", "B"), ("?s", "value", "?x")],
     [[("?t", "step", "?z"), ("?z", "back", "?s")]]),
)


def shape(patterns, arms):
    """Retain term equality, role, variable status, direction and every operator boundary."""
    names = {}

    def symbol(term):
        return term.startswith("?"), names.setdefault(term, len(names))

    def atoms(rows):
        return [tuple(symbol(x) for x in triple) for triple in rows]

    return atoms(patterns), [atoms(arm) for arm in arms]


def bind(source):
    cases = acquire.plan.selected(source)
    signatures = {}
    for key, (method, left, optional) in zip(followup.KEYS, FORMS, strict=True):
        query = cases[key].query
        main, arms = parse_direct(query)
        require(not any(nested for _, nested in arms), "nested right operand")

        def decoded(atoms):
            return [tuple(term.decode() for term in triple) for triple in atoms]

        actual = shape(decoded(main), [decoded(group) for group, _ in arms])
        require(actual == shape(left, optional), "unrelated direct shape")
        signatures[method.__name__] = dict(query_sha256=digest(query), shape_sha256=digest(canonical(actual)))
    return signatures

UNIVERSES = {
    cycle: [("u", "type", "A"), ("v", "type", "A"),
            ("u", "link", "u"), ("u", "link", "v"), ("v", "link", "u"),
            ("u", "value", "v"), ("v", "value", "u"), ("u", "value", '"x"'), ("v", "value", '"x"'),
            ("u", "back", "v"), ("u", "back", '"x"')],
    repeated: [("u", "type", "A"), ("v", "type", "A"),
               ("u", "left", "v"), ("u", "right", "v"), ("v", "left", "u"), ("v", "right", "u"),
               ("u", "repeat", "_:b"), ("u", "repeat", '"x"'), ("u", "end", "u"), ("u", "end", "v")],
    square: [("u", "type", "A"), ("v", "type", "A"),
             ("u", "left", '"x"'), ("u", "right", "v"), ("v", "left", '"x"'), ("v", "right", "v"),
             ("u", "left", "v"), ("v", "left", "v"), ("u", "right", "_:b"), ("v", "right", "_:b")],
    optional_path: [("u", "type", "A"), ("u", "type", "B"), ("v", "type", "B"),
                    ("u", "value", "v"), ("u", "value", '"x"'),
                    ("v", "step", "_:b"), ("v", "step", "v"), ("u", "step", "v"),
                    ("_:b", "back", "u"), ("v", "back", "u")],
}


def audit(form):
    method, left, optional = form
    triples = UNIVERSES[method]
    require(len(set(triples)) == len(triples), "duplicate generator edge")
    records, failures = [], []
    for mask in range(1 << len(triples)):
        graph = [triple for i, triple in enumerate(triples) if mask & (1 << i)]
        expected = fixtures.solve(graph, left, optional)
        total, wrong = method(Relation(graph))
        require(expected == total, f"incorrect count for {method.__name__}, mask {mask}")
        records.append([total, wrong])
        if wrong != expected:
            failures.append((len(graph), mask, expected, wrong))
    require(failures, "mutation not exercised")
    size, mask, actual, mutation = min(failures)
    return dict(universe=digest(canonical(triples)), examples=len(records),
                exact_sha256=digest(canonical(records)), positive=sum(n > 0 for n, _ in records),
                mutation_differences=len(failures),
                witness=dict(edges=size, mask=mask, expected=actual, mutation=mutation))


def verify():
    return {form[0].__name__: audit(form) for form in FORMS}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, nargs="?")
    args = cli.parse_args()
    result = dict(cases=verify())
    if args.source:
        result["source"] = bind(args.source)
    print(json.dumps(result, indent=2, sort_keys=True))
