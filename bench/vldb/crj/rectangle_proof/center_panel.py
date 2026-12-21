"""Operation counts for equal, unequal, overlapping and incomplete witness sets."""
import argparse
from collections import Counter
from dataclasses import asdict
import json

from .activation_shapes import shape
from .center import POLICIES, solve
from .center_checks import controls
from .rent_units import SHAPES, fixture as weighted
from .transfer_units import NAMES, fixture as history
from .window_units import chains


def _panel(n, name):
    if name in ("depth2", "depth9", "depth21"):
        d = int(name[5:])
        graph, (a, b) = chains(n, d, False)
        left = {x: 1 + i % 3 for i, x in enumerate(a)}
        right = {x: 1 + i % 5 for i, x in enumerate(b)}
        price = (4 * d + 2) * n
        target = sum(left.values()) * sum(right.values())
    elif name in NAMES or name in SHAPES:
        graph, left, right, target, price = (history if name in NAMES else weighted)(name, n)
    else:
        (graph, a, b), price = shape(name, n)
        left, right = dict(a), dict(b)
        target = sum(left.values()) * sum(right.values())
    # Tiny shapes get an exact staircase cut in addition to the closed form.
    # Each orientation uses an independent closure and swapped ordered factors.
    count, optimum, runs = controls(graph, left, right, charge=None if n == 12 else price)
    result = controls(graph, right, left, inverse=True, charge=price)
    if (count, optimum, runs) != result or (count, optimum) != (target, price):
        raise ArithmeticError(("orientation or oracle disagreement", n, name))
    return dict(name=name, n=n, cells=len(left) * len(right), count=count, optimum=price,
                arms={plan: asdict(z) for plan, z in runs.items()})


def panel():
    kinds = ("shared", "private", "delayed", "barrier", "split", *NAMES,
             *SHAPES, "depth2", "depth9", "depth21")
    records = [_panel(n, name) for n in (12, 48, 192) for name in kinds]
    summary = {}
    for plan in POLICIES:
        counters = Counter()
        for row in records:
            base = row["arms"]["probe"]["paid"]
            run = row["arms"][plan]
            opt = row["optimum"]
            counters.update(events=run["paid"], calls=run["calls"], deferred=run["deferred"],
                            bulk=run["bulk"], optimal=run["paid"] == opt,
                            exact=run["price"]["combined"] == opt,
                            smaller=run["paid"] < base, larger=run["paid"] > base,
                            weak=run["price"]["combined"] < run["paid"] // 2)
        summary[plan] = counters
    return dict(cases=records, controls=summary, checked_transpose=True)


def wide():
    # The square would have 1,073,741,824 distinct demands. Only the
    # pilot control runs here, no hidden oracle expansion or quadratic pass.
    n = 32768
    d = 2
    graph, (a, b) = chains(n, d, False)
    left = {x: i % 3 + 1 for i, x in enumerate(a)}
    right = {x: i % 5 + 1 for i, x in enumerate(b)}
    run = solve(graph, left, right, policy="capped")
    optimum = (4 * d + 2) * n
    if (run.count != sum(left.values()) * sum(right.values()) or
            run.paid != optimum or run.price.combined != optimum
            or run.calls != n or run.bulk != n * n - n or run.residual):
        raise ArithmeticError("wide chain proof failed")
    return dict(n=n, depth=d, cells=n * n, edges=(2 * d + 2) * n, optimum=optimum,
                paired_formula=2 * n + 8 * d * n - 4 * d - 2 * min(d - 1, 2),
                capped=asdict(run))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true")
    options = parser.parse_args()
    print(json.dumps(wide() if options.wide else panel(), indent=2, sort_keys=True))
