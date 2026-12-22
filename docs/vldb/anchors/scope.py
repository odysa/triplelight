"""Enumerate disjoint stars with a private terminal-closure witness in every component."""

import argparse
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from . import packet, verification
from .. import rescore
from ..cardinality import volume_checked, volume_plan
from ..injection import grammar
from audit_pack import STORE, require
from factor_diagnostic import encoded, write
from factor_panel import LIMITS, SCRATCH
from factor_scope import MANIFEST, mirror
from factor_verified import GUARD, MIN_SPACE
from prepare import digest
from run import TRIPLES

MODES = ("off", "product")
BUDGET = dict(LIMITS, timeout=12, max_rows=100_000)
ARMS = range(2, 5)
MAX_EDGES = 16


@dataclass(frozen=True)
class Shape:
    components: int
    guards: int
    leaves: int
    bare: int


@dataclass(frozen=True)
class Case:
    query: bytes
    names: tuple
    family: str
    size: int
    expected: str | None
    scalar: bool = False


def link(expr):
    return expr[0] == "label" or expr[0] == "inverse" and expr[1][0] == "label"


def inspect(job):
    start, end = b"SELECT * WHERE { ", b" }"
    require(job.query.startswith(start) and job.query.endswith(end), "changed WDBench syntax")
    atoms = grammar.path_tokens(job.query[len(start):-len(end)])
    roots, extra = set(), []
    for s, tokens, o in atoms:
        if len(tokens) == 1 and grammar.variable(tokens[0]):
            return "predicate"
        expr = grammar.syntax(tokens)
        if link(expr):
            extra.append((s, o))
            continue
        if expr[0] != "sequence" or not link(expr[1]) or expr[2][0] not in ("star", "plus") or not link(expr[2][1]):
            return "path"
        if not grammar.variable(s) or grammar.variable(o) or s in roots:
            return "anchor"
        roots.add(s)
    if len(roots) not in ARMS or len(atoms) > MAX_EDGES:
        return "width"
    leaves, guarded = set(), set()
    for s, o in extra:
        if (s in roots) == (o in roots):
            return "coupled"
        root, other = (s, o) if s in roots else (o, s)
        guarded.add(root)
        if grammar.variable(other):
            if other in leaves:
                return "repeated"
            leaves.add(other)
    require({v.decode()[1:] for v in roots | leaves} == job.variables, "different projection")
    return Shape(len(roots), len(extra) - len(leaves), len(leaves), len(roots - guarded))


def cohort(source):
    items = volume_plan.selected(source)
    shapes = {k: inspect(job) for k, job in items.items()}
    eligible = {k: v for k, v in shapes.items() if isinstance(v, Shape)}
    controls, known, small = packet.choose(source)
    require(len(eligible) == 8 and len(set(controls) & eligible.keys()) == 1
            and len(small.keys() & eligible.keys()) == 1, "changed anchored scope")
    accepted = volume_checked.counts(include_repeat=True, include_secondary=True)
    meetings = [m for name, m in rescore.logs() if name.endswith("-meeting")]
    require(len(meetings) == 2 and all(m[k] == "memory_limit" for m in meetings for k in eligible),
            "changed prior outcomes")
    jobs = {}
    for k in [*eligible, *controls]:
        if k in jobs:
            continue
        query = items[k]
        tag = "eligible" if k in eligible else "control" if k in known else "other_small"
        value, expected = known[k] if k in known else (accepted[k], None)
        jobs[k] = Case(query.query, tuple(sorted(query.variables)), tag, value, expected)
    require(len(jobs) == 26, "changed cohort")
    record = dict(assigned=len(items), eligible=len(eligible), excluded=Counter(v for v in shapes.values()
                  if isinstance(v, str)), features={k: Counter(getattr(s, k) for s in eligible.values())
                  for k in Shape.__annotations__}, groups=Counter(v.family for v in jobs.values()),
                  over=sum(jobs[k].size > BUDGET["max_rows"] for k in eligible),
                  eligibility=digest(encoded(list(eligible))), membership=digest(encoded(list(jobs))))
    return list(jobs.values()), record


def order(jobs):
    for family in ("eligible", "control", "other_small"):
        members = [q for q in jobs if q.family == family]
        variants = [False, True] if family == "eligible" else [False]
        for scalar in variants:
            for i, item in enumerate(members):
                request = replace(item, query=mirror(item.query), scalar=True) if scalar else item
                for mode in MODES[::-1] if (i + int(scalar)) % 2 else MODES:
                    yield mode, request


def describe(source):
    jobs, record = cohort(source)
    schedule = [(mode, q.family, q.scalar, digest(q.query), q.names, q.size, q.expected) for mode, q in order(jobs)]
    require(len(schedule) == len({(m, h) for m, _, _, h, *_ in schedule}) == 68, "changed experiment")
    return dict(format="wd-anchors-v1", manifest=MANIFEST, store=STORE, triples=TRIPLES,
                numerical=volume_checked.RECEIPT, typed_plan=verification.PIN, controls=MODES,
                budget=dict(BUDGET, scratch=SCRATCH, minimum_free=MIN_SPACE, margin=GUARD),
                scope=record, attempts=len(schedule), order=digest(encoded(schedule)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, describe(args.checkout))
