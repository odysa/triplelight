"""Freeze the full mixed-bag panel, with each original SELECT kept separate from its COUNT mirror."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys

from ..anchors import packet, scope as prior
from ..cardinality import report, volume_checked
from . import reference, scope
from .partition import require
from factor_diagnostic import encoded, write
from factor_scope import mirror
from prepare import digest

MODES = ("off", "mixed")
SCOPE = "08066162d7847c3928c0274546ef81cccf90c559a827fb457efd213e66485818"
PLAN = reference.OUTPUT / "native-plan.json"


def assignments(source):
    candidates, _ = scope.selected(source)
    jobs, controls, _ = packet.choose(source)
    known = report.anchors()[0]
    lengths = volume_checked.counts(include_repeat=True, include_secondary=True)
    require(not candidates.keys() & controls.keys(), "negative control became eligible")

    def case(k, task, family):
        n, sha = known[k][1] if k in known else (lengths[k], None)
        return prior.Case(task.query, tuple(sorted(task.variables)), family, n, sha)

    eligible = [case(k, job, "eligible") for k, job in candidates.items()]
    small = sorted(
        (q for q in eligible if q.size <= prior.BUDGET["max_rows"]),
        key=lambda q: (q.expected is not None, digest(q.query)),
    )
    large = sorted((q for q in eligible if q not in small), key=lambda q: digest(q.query))
    negative = [case(k, jobs[k], "control") for k in controls]
    require((len(small), len(large), len(negative)) == (47, 56, 16), "changed panel")
    for batch, scalar in (
        (small, False),
        (negative, False),
        (large, False),
        (small, True),
        (large, True),
    ):
        for i, query in enumerate(batch):
            job = replace(query, query=mirror(query.query), scalar=True) if scalar else query
            for mode in MODES[::-1] if (i + int(scalar)) % 2 else MODES:
                yield mode, job


def group(query):
    if query.family == "control":
        return "control"
    suffix = "over" if query.size > prior.BUDGET["max_rows"] else "within"
    return ("count_" if query.scalar else "select_") + suffix


def describe(source):
    require(digest(encoded(scope.profile(source))) == SCOPE, "different path scope")
    panel = list(assignments(source))
    packed = [(m, group(q), digest(q.query), q.names, q.size, q.expected) for m, q in panel]
    require(len(panel) == len({(m, h) for m, _, h, *_ in packed}) == 444, "duplicate request")
    return dict(
        format="wd-mixed-native-v1",
        scope=SCOPE,
        store=prior.STORE,
        corpus=prior.MANIFEST,
        triples=prior.TRIPLES,
        secondary=volume_checked.RECEIPT,
        reference=reference.PIN,
        modes=MODES,
        limits=dict(
            prior.BUDGET, scratch=prior.SCRATCH, minimum_free=prior.MIN_SPACE, margin=prior.GUARD
        ),
        attempts=len(panel),
        assignment=digest(encoded(packed)),
        counts=Counter(group(q) for _, q in panel),
    )


if __name__ == "__main__":
    write(Path(sys.argv[2]), describe(Path(sys.argv[1])))
