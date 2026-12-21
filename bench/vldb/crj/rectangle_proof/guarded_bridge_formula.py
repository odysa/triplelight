"""Check the closed-form clique/bridge separation at every row boundary."""
from collections import Counter
import json

from .guarded_adaptive import Adaptive
from .guarded_bridge import Bridge
from .guarded_bridge_cases import dense_head
from .guarded_scan import Control


class _Rows(Control):
    def _ordinary_row(self, row):
        start = len(self.log)
        super()._ordinary_row(row)
        i, n = row.rank, len(self.p.b.slots)
        rounds = Counter(t for _, t, side, *_ in self.log[start:] if not side)
        if not i:
            expected = {0: n*n}
        elif i == 1:
            expected = {j: 3 if j <= 2 else 1 for j in range(1, n)}
        elif i == 2:
            expected = {1: 3, 3: 2, 4: 2, 5: 2}
            expected.update({j: 1 for j in range(6, n)})
        elif i == 3:
            expected = {1: 1, 2: 2}
            expected.update({j: 1 for j in range(6, n)})
        elif i <= 5:
            expected = {1: 1, 2: 2}
        else:
            expected = {1: 1, 2: 1, 3: 1}
        if dict(rounds) != expected:
            raise ArithmeticError(("changed pair chronology", n, i, rounds))
        if i >= 6 and (self.s["reused"] != (i-3)*n-3*i+18
                       or self.s["positive_entries"] != 7*n+5*i-17):
            raise ArithmeticError(("changed threshold inputs", n, i))


def predicted(n):
    """First completed private row eligible to start service on the next row."""
    i = 13+61//(n-8)
    if (n-1-i)*n <= 9*n+5*i-17:
        return None
    return i


def run(n):
    data = dense_head(n)
    _, a, b = data
    mass = sum(w for _, w in a[1:])*sum(w for _, w in b[1:])
    options = dict(star=False, meeting=True, projection="Marks")
    control = _Rows(*data, **options)
    initial = 1+n*(n-1)
    gate = predicted(n)
    auto = initial if gate is None else 1+gate*n+4*(n-1-gate)
    if n >= 70 and auto != 17*n-55:
        raise ArithmeticError("incorrect large-n cutoff")
    entries = {}
    for name, engine, calls in (
            ("combined", control, initial),
            ("event", Adaptive(*data, **options), initial),
            ("renew", Bridge(*data, **options, refresh=True, budget=2), 7*n-17),
            ("fresh", Adaptive(*data, **options, distinct=True), auto)):
        s = engine.run()
        if (s["calls"] != calls or s["count"] != mass or engine.log != control.log
                or s["events"] != 2*n*n+12*(n-1)-6 or s["positive_entries"] != 12*n-22):
            raise ArithmeticError(("formula mismatch", name, n, s))
        if name == "fresh" and s["activations"] != int(gate is not None):
            raise ArithmeticError("unexpected activation count")
        entries[name] = calls
    return dict(n=n, activation_after=gate, events=s["events"], positive=s["positive_entries"],
                calls=entries)


if __name__ == "__main__":
    for size in (*range(9, 81), 96, 127, 192):
        print(json.dumps(run(size), sort_keys=True), flush=True)
