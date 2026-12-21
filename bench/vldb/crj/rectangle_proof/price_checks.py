"""Finite certificate checks and paired medians from raw solver profiles."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
from statistics import median

from ..oracle.cut import minimum
from .live_checks import _instances
from .price_shapes import CASES, shape
from .rectangle_checks import _staircase
from .sparse_cut import solve as cut
from .sparse_price import solve
from .walks import Snapshot


def _additional():
    rng = Random(77428)
    for _ in range(10000):
        size = rng.randrange(1, 11)
        known = rng.random() > .02
        density = rng.choice([0, .05, .1, .2, .5, .7, 1]) if known else 0
        edges = [e for e in product(range(size), repeat=2) if rng.random() < density]
        graph = Snapshot(range(size), edges, known=known)
        left, right = (sorted(rng.sample(range(size + 3), rng.randrange(size + 4))) for _ in (0, 1))
        yield ("extended", graph, left, right, rng.choice([False, True]), rng.choice([False, True]),
               rng.choice(("first", "meeting", "direct")))


def _finite(graph, left, right, plus, inverse, model):
    a = [(s, i + 1) for i, s in enumerate(left)]
    b = [(t, i + 2) for i, t in enumerate(right)]
    cfg = dict(plus=plus, inverse=inverse, model=model)
    plan, price, fallback = solve(graph, a, b, **cfg)
    control, _ = cut(graph, a, b, **cfg, method="delete")
    vertices = set(left) | set(right)
    explicit = {(s, t): _staircase(graph, vertices, s, t, plus, inverse, model)
                for s, t in product(left, right)}
    plan.check(explicit)
    closure = graph.closure(left, plus, inverse)
    count = sum(x * y for s, x in a for t, y in b if t in closure[s])
    exact = minimum(explicit).cost
    if (control.count != count or price.count != count or exact != control.optimum
            or exact != plan.cost or not price.lower <= exact <= price.upper):
        raise ArithmeticError("wrong optimum, cost interval or weighted count")
    return price, fallback, control


def finite():
    results = defaultdict(Counter)
    losses = []
    gaps = []
    for cases in (_instances(), _additional()):
        for family, *args in cases:
            row = results[family]
            index = row["cases"]
            try:
                price, fallback, control = _finite(*args)
            except ArithmeticError as exc:
                raise ArithmeticError(f"{family} case {index}") from exc
            exact = control.optimum
            row["cases"] += 1
            row["optimum"] += exact
            row["base_exact"] += price.marks_matching == exact
            direct = price.marks_matching + price.direct
            dual = direct + price.exhaustion
            row["with_direct_exact"] += direct == exact
            row["with_exhaustion_exact"] += dual == exact
            row["with_omissions_exact"] += max(dual, price.omissions) == exact
            row["lower_exact"] += price.lower == exact
            row["greedy_exact"] += price.greedy == exact
            row["trimmed_exact"] += price.trimmed == exact
            row["upper_exact"] += price.upper == exact
            row["skipped"] += fallback is None
            row["with_exceptions"] += price.exceptions > 0
            row["skipped_with_exceptions"] += fallback is None and price.exceptions > 0
            row["full_probes"] += price.full_probes
            probes = fallback.events_read if fallback else price.paired + price.full_probes
            arcs = fallback.arcs if fallback else 0
            row["probes"] += probes
            row["arcs"] += arcs
            row["delete_probes"] += control.events_read
            row["delete_arcs"] += control.arcs
            if fallback is not None:
                gaps.append([family, index, price.lower, exact, price.upper])
            if probes > control.events_read or arcs > control.arcs:
                losses.append([family, index, probes, control.events_read, arcs, control.arcs])
    return dict(totals=results, regressions=losses, intervals=gaps)


def _samples(records, name, reverse):
    _, expected = shape(name, reverse)
    choices = ["price", "cut"] + ([] if expected[2] else ["formula"])
    trials = {arm: [] for arm in choices}
    for arm in trials:
        for index in range(records["rounds"]):
            row = records.pop((name, reverse, arm, index))
            if (row["status"] != "ok" or (row["count"], row["cost"], row["exceptions"]) != expected
                    or min(row["cpu_ns"], row["wall_ns"], row["peak_bytes"]) <= 0):
                raise ArithmeticError(f"incomplete or incorrect profile for {name} {reverse} {arm}")
            trials[arm].append(row)
    return trials


def summarize(path):
    with path.open() as stream:
        metadata = json.loads(next(stream))
        code = Path(__file__).parent
        for name, digest in metadata["sources"].items():
            src = (code.parent / "oracle" if name == "cut.py" else code) / name
            if sha256(src.read_bytes()).hexdigest() != digest:
                raise ArithmeticError(f"source changed since timing {name}")
        records = dict(rounds=metadata["rounds"])
        for line in stream:
            row = json.loads(line)
            key = row["name"], row["reverse"], row["method"], row["index"]
            if key in records:
                raise ArithmeticError("duplicate trial")
            records[key] = row
    for name in CASES:
        for reverse in (False, True):
            trials = _samples(records, name, reverse)
            panel = {"name": name, "reverse": reverse}
            for arm, samples in trials.items():
                panel[arm] = {k: median(r[k] for r in samples)
                              for k in ("cpu_ns", "wall_ns", "peak_bytes", "probes", "arcs")}
                if arm != "price":
                    panel[arm]["paired_cpu_wins"] = sum(
                        a["cpu_ns"] < b["cpu_ns"] for a, b in zip(trials["price"], samples))
            print(json.dumps(panel, sort_keys=True))
    if records.keys() != {"rounds"}:
        raise ArithmeticError("unexpected trial")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", type=Path)
    chosen = cli.parse_args()
    if chosen.profile is None:
        print(json.dumps(finite(), sort_keys=True, separators=(",", ":")))
    else:
        summarize(chosen.profile)
