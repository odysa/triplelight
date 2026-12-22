"""Pinned lexical census, independent of the Rust algebra recognizer."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import sys

from ..anchors import packet, scope
from ..cardinality import report, volume_checked, volume_plan
from ..injection import grammar
from .. import rescore
from .partition import require
from factor_diagnostic import encoded
from prepare import digest


@dataclass(frozen=True)
class Shape:
    walks: int
    fixed: int
    guards: int
    leaves: int


def inspect(job):
    left, right = b"SELECT * WHERE { ", b" }"
    require(job.query.startswith(left) and job.query.endswith(right), "unknown WDBench syntax")
    patterns = grammar.path_tokens(job.query[len(left) : -len(right)])
    roots, plain = set(), []
    for s, tokens, o in patterns:
        if len(tokens) == 1 and grammar.variable(tokens[0]):
            return "predicate"
        expr = grammar.syntax(tokens)
        if scope.link(expr):
            plain.append((s, o))
            continue
        if (
            expr[0] != "sequence"
            or not scope.link(expr[1])
            or expr[2][0] not in ("star", "plus")
            or not scope.link(expr[2][1])
        ):
            return "expression"
        if not grammar.variable(s) or grammar.variable(o) or s in roots:
            return "anchor"
        roots.add(s)
    walks = len(roots)
    if not walks or walks >= 4 or len(patterns) > 16:
        return "width"
    extra = []
    for s, o in plain:
        if grammar.variable(s) != grammar.variable(o):
            var = s if grammar.variable(s) else o
            if var not in roots:
                roots.add(var)
                continue
        extra.append((s, o))
    if len(roots) == walks:
        return "no_fixed_component"
    if len(roots) > 4:
        return "components"
    leaves = set()
    for s, o in extra:
        if (s in roots) == (o in roots):
            return "unassigned_or_coupled"
        leaf = s if o in roots else o
        if grammar.variable(leaf):
            if leaf in leaves:
                return "shared_leaf"
            leaves.add(leaf)
    require({v.decode()[1:] for v in roots | leaves} == job.variables, "projection changed")
    return Shape(walks, len(roots) - walks, len(extra) - len(leaves), len(leaves))


def selected(source):
    jobs = volume_plan.selected(source)
    shapes = {k: inspect(job) for k, job in jobs.items()}
    eligible = {k: jobs[k] for k, sh in shapes.items() if isinstance(sh, Shape)}
    require(
        all(packet.stage(job) == "sequence" for job in eligible.values()), "different reference grammar"
    )
    return eligible, shapes


def profile(source):
    candidates, shapes = selected(source)
    old = report.anchors()[0]
    lengths = volume_checked.counts(include_repeat=True, include_secondary=True)
    earlier = [m for name, m in rescore.logs() if name.endswith("-meeting")]
    require(len(earlier) == 2, "missing historical comparison")
    total = Counter()
    pairs = Counter()
    for k in candidates:
        if k in old:
            grade = "typed"
            if k in lengths:
                require(old[k][1][0] == lengths[k], "count conflict")
        elif k not in lengths:
            grade = "unknown"
        else:
            n = lengths[k]
            grade = "over" if n > 100000 else "within" if n else "empty"
        total[grade] += 1
        if all(m[k] == "memory_limit" for m in earlier):
            pairs[grade] += 1
    return dict(
        corpus=2658,
        paths=len(shapes),
        admitted=len(candidates),
        exclusions=Counter(sh for sh in shapes.values() if isinstance(sh, str)),
        features={
            key: Counter(getattr(shapes[k], key) for k in candidates) for key in Shape.__annotations__
        },
        roster=digest(encoded(list(candidates))),
        selected_queries=digest(encoded(sorted(digest(q.query) for q in candidates.values()))),
        evidence=total,
        paired_memory=pairs,
    )


if __name__ == "__main__":
    sys.stdout.buffer.write(encoded(profile(Path(sys.argv[1]))))
