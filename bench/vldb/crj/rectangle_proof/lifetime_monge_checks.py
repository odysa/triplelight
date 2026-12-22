"""Independent checks for the single-frontier Monge release algorithm."""
from collections import Counter
from itertools import product
import json
from pathlib import Path
from random import Random
import sys

from .lifetime_activation import Activation
from .lifetime_activation_cases import _hub
from .lifetime_completion import verify
from .lifetime_monge import Monge
from .lifetime_order_checks import orders
from .lifetime_release import peak
from .lifetime_release_checks import _large, _path, _small


def _frontier(m, n, points, rest, cap, stats):
    """Compute every reachable release position directly, with both edge prices."""
    actual = Monge(m, n, points, rest)
    cuts = []
    ok = actual._sweep(cap, cuts, None)
    row_refund, col_refund = [-v for v in rest[0]], [-v for v in rest[1]]
    for r, c, x, y in points:
        row_refund[r] += x
        col_refund[c] += y
    up = [False]*(n+1)
    witness = []
    for i in range(m+1):
        current = [False]*(n+1)
        entries = []
        for j in range(n+1):
            balance = (sum(x+y for r, c, x, y in points if r < i or c < j)
                       - sum(row_refund[:i])-sum(col_refund[:j]))
            if i == j == 0:
                current[0] = cap >= 0
            if i and up[j] and balance+row_refund[i-1] <= cap:
                current[j] = True
                entries.append(j)
            if j and current[j-1] and balance+col_refund[j-1] <= cap:
                current[j] = True
        if entries:
            witness.append(max(entries))
        up = current
    if up[-1] != ok or cuts != witness:
        raise ArithmeticError(("crossing", cap, m, n, points, rest, witness, cuts))
    stats.update(caps=1, reachable=int(ok), inspected=(m+1)*(n+1), cuts=len(cuts))
    if ok:
        word = actual.word(cap)
        if peak(word, points, rest) > cap:
            raise ArithmeticError("invalid price")
        stats.update(clamped=sum(a > b for a, b in zip(cuts, cuts[1:])))


def _thresholds():
    stats = Counter()
    charges = list(product(range(2), repeat=2))
    for m, n in ((2, 3), (3, 2)):
        for fees in product(charges, repeat=m*n):
            points = [(*divmod(i, n), x, y) for i, (x, y) in enumerate(fees) if x+y]
            for budget in range(sum(map(sum, fees))+1):
                _frontier(m, n, points, ([0]*m, [0]*n), budget, stats)
    rng = Random(390)
    for z in range(1_000):
        m, n = rng.randint(1, 12), rng.randint(1, 12)
        rest = [0]*m, [0]*n
        points = []
        for i, j in product(range(m), range(n)):
            if rng.randrange(z % 10+1):
                continue
            x, y = rng.randint(1, 32), rng.randint(1, 64)
            rest[0][i] += rng.randint(0, x)
            rest[1][j] += rng.randint(0, y)
            points.append((i, j, x, y))
        best = Activation(m, n, points, rest).exact()
        if Monge(m, n, points, rest).exact() != best:
            raise ArithmeticError("stripe comparison")
        for budget in (best-1, best, best+1):
            _frontier(m, n, points, rest, budget, stats)
    return stats

def _binary():
    """Test fixed-cap monotonicity without assuming additive prices."""
    stats = Counter()
    n = 4
    full = (1 << n)-1

    def verify_grid(bits):
        grid = [(bits >> (n*i)) & full for i in range(n)]
        # For uppers a, lowers b, no b-only column left of any a-only column.
        valid = all(not (b & ~a & ((1 << (a & ~b).bit_length())-1))
                    for i, b in enumerate(grid) for a in grid[:i])
        previous, tip = 1, 0
        for row in grid:
            reached = row & previous
            for _ in range(n-1):
                reached |= row & (reached << 1)
            tip = (row & ((1 << (tip+1))-1)).bit_length()-1
            if tip >= 0:
                while row & (1 << (tip+1)):
                    tip += 1
            if tip != reached.bit_length()-1:
                if valid:
                    raise ArithmeticError(("monotone grid", bits))
                stats["outside_errors"] += 1
                return
            previous = reached
        stats.update(monotone=int(valid), accepting=int(valid and tip == n-1))

    for bits in range(1 << (n*n)):
        verify_grid(bits)
    stats["grids"] = 1 << (n*n)
    return stats

def _ledger(n, mode):
    row = _large(n, mode, Monge)
    if mode == "hub":
        points = _hub(n)
    else:
        points = ((i, i if mode == "diagonal" else n-i-1, 1, 1) for i in range(n))
    stats = Counter()
    if Monge(n, n, points).exact(stats=stats) != row["peak"]:
        raise ArithmeticError("large search")
    row["discovery"] = stats
    return row


if __name__ == "__main__":
    output = dict(grids=_binary(), orders=orders(), exhaustive_and_seeded=_small(Monge),
                  thresholds=_thresholds(),
                  paths=[_path(n, mode, Monge) for mode in ("hub", "bridge", "ring")
                         for n in (2, 3, 5, 16, 127)],
                  completion=verify(Path(sys.argv[1]).read_bytes(), Monge),
                  ledgers=[_ledger(32_768, "hub"), _ledger(4_096, "diagonal"),
                           _ledger(32_768, "reverse")])
    print(json.dumps(output, indent=2))
