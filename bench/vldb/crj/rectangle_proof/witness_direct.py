"""Tight direct-only products. A short opening can also expose both direct axes."""
from itertools import product
import json

from .front_panel import _digest
from .walks import Snapshot
from .witness_audit import Watch
from .witness_checks import reference
from .witness_join import solve
from .witness_panel import _checked


def direct(n, spill):
    left = dict.fromkeys(range(n), 1)
    if spill:
        start = n+1+n*n
        right = dict.fromkeys(range(start, start+n), 1)
        edges = [(0, n), *((n, v) for v in range(n+1, start))]
        edges.extend(product(range(1, n+1), right))
    else:
        start = n
        right = dict.fromkeys(range(start, start+n), 1)
        edges = product(left, right)
    return Snapshot(range(start+n), edges), left, right


def trial(n, spill):
    data = direct(n, spill)
    order = "row" if spill else "ends"
    optimum = n*n+int(spill)
    arms = {}
    for index in ("none", "old", "fresh", "both", "seed"):
        watch = Watch(data[0])
        s = _checked(solve(watch, *data[1:], order=order, direct=index))
        if s["count"] != n*n or not optimum <= s["paid"] <= 2*optimum:
            raise ArithmeticError("payment envelope")
        if not arms:
            events = watch.log
        elif events != watch.log:
            raise ArithmeticError("different paid trajectory")
        arms[index] = s
    if n <= 12:
        count, opt, raw = reference(data, order, False, False, (1, 4))
        if opt != optimum or count != n*n or events != raw:
            raise ArithmeticError("different exact price")
    if arms["seed"]["calls"] != arms["both"]["calls"]:
        raise ArithmeticError("seed lost direct coverage")
    if spill and (len(events) != 2*n*n or arms["both"]["old_skips"] != n*(n-1)
                  or arms["seed"]["seed_scans"] != n*(n-2)):
        raise ArithmeticError("unexpected old hits")
    if not spill and n >= 8 and 2*arms["none"]["calls"] <= len(events):
        raise ArithmeticError("missing necessity witness")
    return dict(n=n, order=order, family="late" if spill else "complete", cells=n*n,
                event_opt=optimum, ordered_sha256=_digest(events), arms=arms)


if __name__ == "__main__":
    for size, old in product((3, 8, 12, 64, 192), (False, True)):
        print(json.dumps(trial(size, old), sort_keys=True))
