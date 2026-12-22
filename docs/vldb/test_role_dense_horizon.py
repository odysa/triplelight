"""Independent path enumeration and direct traversal of every positive trigger prefix."""

from collections import defaultdict, deque
from fractions import Fraction
from itertools import combinations_with_replacement
from unittest import TestCase

from . import role_dense_horizon as model
from .role_front import header


def direct(n, control, unit):
    return [min(Fraction(unit*(p+j), control[j]) for j in range(1, p+1)) for p in range(1, n+1)]


def paths(n):
    for bits in range(1 << (n-1)):
        path = [i for i in range(1, n) if bits & (1 << (i-1))]+[n]
        costs = model.price(n, path)
        yield Fraction(costs["ratio"]), costs["copies"]


def tape(start, graph):
    seen = {start}
    q = deque([start])
    while q:
        for v in graph[q.popleft()]:
            yield v
            if v not in seen:
                seen.add(v)
                q.append(v)
        yield None


def count(rows, query):
    forward, reverse = defaultdict(list), defaultdict(list)
    for i, p, j in rows:
        if p == 0:
            forward[i].append(j)
            reverse[j].append(i)
    (root, _), = query["left"]
    active = []
    f, left = tape(root, forward), set()
    for t, _ in query["right"]:
        if t in left:
            continue
        r = tape(t, reverse)
        while True:
            a, b = next(f), next(r)
            active.append((t, a, b))
            left.add(a)
            if a == t or b == root:
                break
    return active


class Horizon(TestCase):
    def test_lower_bound(self):
        for n in range(1, 129):
            profile = model.comparator(n)
            result = model.best(n)
            self.assertEqual(list(model.envelope(profile, 336+header(n))),
                             direct(n, profile, 336+header(n)))
            self.assertEqual(model.minimum_copy(n, Fraction(result["ratio"]))["copies"],
                             result["copies"])

    def test_arbitrary_steps(self):
        for sequence in combinations_with_replacement(range(1, 8), 8):
            control = [0, *sequence]
            self.assertEqual(list(model.envelope(control, 1)), direct(8, control, 1))

    def test_transfer_limit(self):
        for n in range(1, 12):
            table = list(paths(n))
            result = model.best(n)
            self.assertEqual((Fraction(result["ratio"]), result["copies"]), min(table))
            for limit in range(n*(n-1)//2+1):
                result = model.limited(n, limit)
                self.assertEqual((Fraction(result["ratio"]), result["copies"]),
                                 min((r, c) for r, c in table if c <= limit))

    def test_schedule(self):
        for n in (*range(1, 17), 32, 64, 128):
            previous = []
            for k in range(1, n+1):
                rows, q = model.instance(n, k)
                self.assertEqual(q["positive"], n)
                history = count(rows, q)
                self.assertEqual(len(history), 2*n+1)
                self.assertEqual(history[:max(0, k-2)], previous[:max(0, k-2)])
                self.assertEqual([t for t, _, _ in history], [*range(1, k)]+[k]*(2*n+2-k))
                self.assertEqual(history[-1][1], k)
                previous = history
