"""Small exhaustive checks against subsets and the explicit two-edition schedule."""

import sys
import unittest
from itertools import combinations, product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from boundary import Boundary
from build import choose, color, geometry
from certificates import Instance
from compile_plans import checked
from controls import execute
from fixed import fixed
from program import compile_plan, padded, play
from replay import sequence, table
from rotate import decode, rotate, run
from subscriptions import Roster


def selections(keys):
    items = sorted(keys)
    for n in range(len(items) + 1):
        for subset in combinations(items, n):
            yield set(subset)


def roster(*batches):
    events = [v for b in batches for v in b]
    return Roster("test", 1, max(events) + 1, events, list(map(len, batches)))


def fits(load, spans, selected, slots):
    return all(
        base + sum(not (spans[k][0] <= t < spans[k][1]) for k in selected) <= slots
        for t, base in enumerate(load)
    )


class Select(unittest.TestCase):
    def test_trial_against_subsets(self):
        spans = dict(enumerate(combinations(range(4), 2)))
        spans[6] = spans[1]
        count = 0
        for slots in (0, 1, 2):
            for profile in product(range(slots + 1), repeat=3):
                load = profile + (0,)
                for allowed in selections(spans):
                    arcs = {i: spans[i] for i in allowed}
                    optimum = max(
                        len(candidate)
                        for candidate in selections(arcs)
                        if len(candidate) <= slots and fits(load, arcs, candidate, slots)
                    )
                    for reverse in (False, True):
                        result = choose(load, arcs, slots, reverse)
                        self.assertLessEqual(result, allowed)
                        self.assertTrue(fits(load, arcs, result, slots))
                        self.assertEqual(len(result), optimum)
                    count += 1
        self.assertEqual(count, 4608)

    def test_read_before_install(self):
        # The next write is listed before the read that releases its address.
        sub = roster((0,), (1, 0, 1), (1,))
        instance = Instance(sub, slots=1)
        tags, bits = compile_plan(instance, [0, 1])
        self.assertEqual(tags[1][:2], bytes([64, 128]))
        got = list(play(sub, 1, (tags, bits), [0, 1]))
        self.assertEqual(got[1], (bytes([1, 0, 1]), 1, 2))
        self.assertEqual(got[-1], (bytes([1]), 2, 2))
        with self.assertRaises(AssertionError):
            list(play(sub, 1, ([tags[0], padded(bytes([64, 192])), tags[2]], bits), [0, 1]))
        with self.assertRaises(AssertionError):
            list(play(sub, 1, (tags, [bits[0], bytes(8), bits[2]]), [0, 1]))

    def test_links_against_explicit_intervals(self):
        runs = 0
        for rows in product(((0,), (1,), (1, 0)), repeat=4):
            if all(r == (1,) for r in rows):
                continue
            sub = roster(*rows)
            for slots in (1, 2):
                one = Instance(sub, slots=slots)
                n = len(one.events)
                for keep in selections(one.intervals):
                    if any(
                        sum(
                            one.events[i][0] <= t < one.events[one.intervals[i][0]][0] for i in keep
                        )
                        > slots
                        for t in range(len(rows))
                    ):
                        continue
                    reset = execute(one, sorted(keep))["cost"]
                    load, arcs = geometry(one, keep)
                    links = choose(load, arcs, slots)
                    stream, update = color(one, keep, arcs, links)
                    codes = [
                        dict(
                            links=len(links), batches=[s.hex() for s in stream], update=update.hex()
                        )
                    ]
                    codes.extend(fixed(one, keep, mode) for mode in ("main", "pin"))
                    for code in codes:
                        _, decoded = decode(sub, code, slots)
                        bridge = {
                            key for _, writes, _ in decoded for key, _, link in writes if link
                        }
                        self.assertLessEqual(bridge, arcs.keys())
                        if "update" in code:
                            self.assertEqual(bridge, links)
                        for dirty in selections(range(sub.width)):
                            old = [1] * sub.width
                            new = [int(j not in dirty) for j in range(sub.width)]
                            result, _ = run(sub, code, sequence((old, new)), slots)
                            two = Instance(sub, dirty, slots)
                            explicit = (
                                keep
                                | {i + n for i in keep}
                                | {
                                    i
                                    for i, (end, fee) in two.intervals.items()
                                    if fee and two.events[end][1] in bridge
                                }
                            )
                            baseline = execute(two, sorted(explicit))
                            self.assertEqual(result[0]["cost"], reset)
                            self.assertLessEqual(result[1]["cost"], reset)
                            for field in ("cost", "writes", "rent", "hits"):
                                self.assertEqual(sum(t[field] for t in result), baseline[field])
                            self.assertEqual(result[1]["checks"], len(bridge - dirty))
                            runs += 1
        self.assertGreater(runs, 5000)


def prices(*labels):
    return dict(labels=bytes(9 * p + q for p, q in labels).hex(), cuts=[])


class Proof(unittest.TestCase):
    def setUp(self):
        self.sub = roster((0,), (0,))
        self.solver = Instance(self.sub, slots=1)
        self.root = prices((16, 8), (8, 0))

    def test_branch(self):
        node = dict(start=0, branches=[self.root, self.root])
        cert = dict(keep=[0], root=prices((0, 0), (0, 0)), partition=node)
        score = checked(self.solver, cert)
        self.assertEqual((score["leaves"], score["depth"], score["cost"]), (2, 1, 3))
        for malformed in [
            dict(start=0, branches=[self.root]),
            dict(start=1, branches=[self.root, self.root]),
            dict(start=0, branches=[self.root, node]),
            dict(start=0, branches=[self.root, cert["root"]]),
            dict(start=0, branches=[self.root, self.root], extraneous=True),
        ]:
            with self.assertRaises(AssertionError):
                checked(self.solver, dict(cert, partition=malformed))

    def test_invalid(self):
        cert = dict(keep=[0], root=self.root)
        for root in [
            prices((17, 0), (8, 0)),
            prices((16, 8), (8, 1)),
            prices((16, 8)),
            dict(self.root, cuts=[[0, 0]]),
            dict(self.root, cuts=[[0, 8], [0, 8]]),
            dict(self.root, cuts=[[0, True]]),
            dict(self.root, cuts=[[2, 1]]),
        ]:
            with self.assertRaises(AssertionError):
                checked(self.solver, dict(cert, root=root))
        for keep in [[0, 0], [True], [1], [], [0.0]]:
            with self.assertRaises(AssertionError):
                checked(self.solver, dict(cert, keep=keep))
        with self.assertRaises(AssertionError):
            execute(Instance(self.sub, {0}, 1), [0, 1, 2])
        with self.assertRaises(AssertionError):
            execute(Instance(self.sub, set(), 1), [1, 0])
        with self.assertRaises(AssertionError):
            execute(Instance(self.sub, slots=0), [0])

    def test_boundary(self):
        for count in (1, 2):
            sub = roster(*([(0,), (0,), (1,), (1,)][: 2 * count]))
            for slots in (1, 2):
                root = prices(*([(16, 8), (8, 0)] * count))
                gate = Boundary(sub, root, 3 * count, slots)
                for dirty in selections(range(count)):
                    result = gate.check(dirty)
                    self.assertEqual(result["pressure"], 2 * min(slots, count - len(dirty)))
        unique = roster((0,))
        self.assertEqual(Boundary(unique, prices((16, 0)), 2, 1).check(set())["best"], 0)
        fractional = prices((16, 8), (7, 0))
        self.assertEqual(Boundary(self.sub, fractional, 3, 1).gap, 2)

    def test_header_and_tables(self):
        for mask, n, dest in [(0, 1, 0), (2, 1, 0), (3, 2, 0), (1, 2, 2), (1, 2, 64)]:
            with self.assertRaises(AssertionError):
                rotate(mask.to_bytes(8, "little") + dest.to_bytes(8, "little"), n)
        code = fixed(self.solver, {0}, "main")
        a, b = code["batches"]
        for batches in [[a, a], [b, a], [a, b[:-2] + "10"], [a[:2], b]]:
            with self.assertRaises(AssertionError):
                decode(self.sub, dict(code, batches=batches), 1)
        for bad in ["0" * 15, "0" * 15 + "2", "0" * 17]:
            with self.assertRaises(AssertionError):
                table(self.sub, bad)
        with self.assertRaises(AssertionError):
            run(self.sub, code, [(set(), [1].__getitem__, [1]), (set(), [0].__getitem__, [0])], 1)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    unittest.main()
