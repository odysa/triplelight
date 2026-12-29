"""Independent small games and direct enumeration of every prefix."""

from collections import Counter
from fractions import Fraction as Q
from itertools import product
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from bench.vldb.crj.oracle.cut import Certificate
from game import check, cost, evaluate, robust
from capflow import Network


def direct(curves, roots, mode):
    prices = range(1, roots + 1) if mode else [1, roots]
    opt = {k: min(cost(h, k) for h in curves) for k in prices}

    def solver(weights):
        return min(curves, key=lambda h: evaluate(h, weights))

    result = robust(solver, roots, all_caps=mode)
    v = Q(result["value"])
    w = result["dual"]
    need = result["support"]
    check(sum(Q(p) for _, p in need) == 1, "probability")
    check(min(evaluate(h, w) for h in curves) == v * sum(opt[k] * a for k, a in w), "lower")
    for k in prices:
        upper = sum(Q(p) * cost(h, k) for h, p in need)
        check(upper <= v * opt[k], "upper")
    return v


def games():
    rng = Random(0x317)
    count = 0
    for r in range(1, 11):
        for _ in range(60):
            curves = set()
            for _ in range(rng.randrange(2, 13)):
                mult = Counter(rng.choices(range(1, r + 1), k=rng.randrange(2, 45)))
                curves.add(tuple(sorted(mult.items())))
            a = direct(curves, r, False)
            b = direct(curves, r, True)
            check(a <= b and (2 * b - 1) ** 2 <= r, "general guarantee")
            count += int(a < b)
    return count


def cuts():
    rng = Random(0x313)
    cases = checks = vectors = 0
    for r, length in [(2, 2), (3, 2), (3, 3), (4, 2)]:
        for _ in range(24):
            streams = {
                (role, i): [(role, j, rng.randrange(2)) for j in range(length)]
                for role in "fr"
                for i in range(r)
            }
            demands = {}
            for i, j in product(range(r), repeat=2):
                if i == 0 and j == 0 or rng.randrange(3):
                    x, y = rng.randint(1, length), rng.randint(1, length)
                    jumps = [(a, b) for a in range(1, x) for b in range(1, y) if rng.randrange(2)]
                    demands[i, j] = Certificate.witnesses(x, y, jumps)
            network = Network(streams, demands)
            cuts = []
            for lengths in product(range(length + 1), repeat=2 * r):
                vectors += 1
                if not all(
                    any(lengths[i] >= x and lengths[r + j] >= y for x, y in certificate.points)
                    for (i, j), certificate in demands.items()
                ):
                    continue
                counts = Counter(a for t, n in zip(streams.values(), lengths, strict=True) for a in t[:n])
                cuts.append([sum(min(k, m) for m in counts.values()) for k in range(1, r + 1)])
            for prices in [
                *(((k, 1),) for k in range(1, r + 1)),
                tuple((k, k + 1) for k in range(1, r + 1)),
                ((1, 2**70), (r, 1)),
            ]:
                _, h, answer = network.optimize(prices, None)
                best = min(sum(w * values[k - 1] for k, w in prices) for values in cuts)
                check(answer["lower"] == evaluate(h, prices) == best, "exhaustive")
                checks += 1
            cases += 1
    return cases, vectors, checks


if __name__ == "__main__":
    print("600 games. Strict separations:", games(), flush=True)
    print("Cut instances, prefix vectors, checked prices:", *cuts(), flush=True)
