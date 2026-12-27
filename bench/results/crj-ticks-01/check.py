"""Run with python3 -IB check.py. No graph, worker or sibling repository needed."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from math import isqrt, sqrt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact
from clock import Ceiling, Clock, Edge


def simulate_trace():
    """Match the independent schedule in replay.mjs, without importing JS."""
    state = 0xf7090783
    digest = sha256()
    events = 0

    def rnd(n):
        nonlocal state
        state = (state*1664525 + 1013904223) % (1 << 32)
        return state*n >> 32

    def pick(side):
        possible = [i for i, row in enumerate(pool[side])
                    if len(row) < cap or any(not h.done for h in row)]
        if not possible:
            return None
        key = possible[rnd(len(possible))]
        row = pool[side][key]
        pending = [j for j, h in enumerate(row) if not h.done]
        if len(row) < cap and (not pending or not rnd(2)):
            index = len(row)
            row.append(clock.expose(side, key))
        else:
            index = pending[rnd(len(pending))]
        return key, index, row[index]

    for cap in range(2, 9):
        for j in range(32):
            q = 64 + 17*j
            clock = Clock(cap, q)
            pool = [[[] for _ in range(4)] for _ in range(2)]
            for _ in range(1 + j*137 % (cap*7)):
                pair = pick(0), pick(1)
                if None in pair:
                    break
                while True:
                    e = clock.step(pair[0][2], pair[1][2])
                    row = [cap, q, e.ticks]
                    for key, index, h in pair:
                        c = h.position
                        edge = c.edge
                        row.extend([key, index, c.reserve, h.share, h.private, c.closed, c.paid,
                                    c.mass, edge.incoming, edge.outgoing, int(edge.claimed is not None),
                                    edge.claimed or 0, int(h.done), int(edge.won)])
                    digest.update((",".join(map(str, row))+"\n").encode())
                    events += 1
                    if e.deliveries:
                        break
    return events, digest.hexdigest()


def order(pair, side):
    return pair[::-1] if side else pair


class Bounded(unittest.TestCase):
    def test_wire_trace(self):
        self.assertEqual(simulate_trace(), (4474, "735bf77002d56a60b79437febcf230680c829c17208b368f4c000672fa4a9905"))

    def test_guarded_squares(self):
        top = (1 << 32) - 1
        for n in (2, 3, 4, 9, 64, 127, 511, 65535**2, top-1, top):
            for q in (64, 100, 1 << 30, top):
                up = Ceiling(n, q)
                for z in (0, 1, n, q, n*q-1, n*q):
                    expected = 1 + isqrt((z*z-1)//n) if z else 0
                    self.assertEqual(up(z), expected)
                for z in (-1, n*q+1):
                    with self.assertRaises(ValueError):
                        up(z)
        for n, q in [(1, 64), (top+1, 64), (2, 63), (2, top+1), (3.5, 64)]:
            with self.assertRaises(ValueError):
                Clock(n, q)

    def test_scope(self):
        a, b = Clock(2), Clock(2)
        x, y = a.expose(0, "a"), b.expose(1, "a")
        with self.assertRaises(ValueError):
            a.step(x, y)
        with self.assertRaises(ValueError):
            a.step(x, x)
        self.assertEqual((x.share, y.share), (0, 0))

    def test_ties_and_zero_service(self):
        c = Clock(4, 64)
        self.assertEqual(c.advance(c.expose(0, 7), c.expose(1, 7)), 3)
        self.assertEqual(c.advance(c.expose(0, 7), c.expose(1, 7)), 3)
        heads = c.expose(0, 7), c.expose(1, 7)
        e = c.step(*heads)
        self.assertEqual((e.ticks, e.activations, e.deliveries), (32, 3, 3))
        x, y = (h.position.edge for h in heads)
        self.assertIs(x.owner(), x)
        self.assertEqual((x.claimed, y.claimed), (64, 0))
        extra = c.expose(0, 7), c.expose(1, 7)
        event = c.step(*extra)
        self.assertEqual((event.ticks, event.deliveries), (0, 1))
        self.assertEqual((extra[0].share, extra[0].private, extra[1].private), (0, 0, 0))
        with self.assertRaises(ValueError):
            c.expose(0, 7)
        with self.assertRaises(ValueError):
            c.advance(*extra)

    def test_allocation_changes_even_on_exact_grid(self):
        for q in (64, 1 << 30):
            clock = Clock(4, q)
            a, b, c = object(), object(), object()
            clock.advance(clock.expose(0, b), clock.expose(1, b))
            first = clock.expose(0, a)
            clock.advance(first, clock.expose(1, b))
            clock.advance(clock.expose(0, a), clock.expose(1, c))
            clock.advance(clock.expose(0, a), clock.expose(1, c))
            fourth, other = clock.expose(0, a), clock.expose(1, b)
            event = clock.step(fourth, other)
            self.assertEqual((event.ticks, event.activations, event.deliveries), (q//4, 1, 1))
            self.assertEqual(fourth.position.edge.claimed, q//2)
            self.assertEqual(clock.due(other), q//4)
            # First-exposure discount would go entirely to the parked first copy.
            prior = (q-first.share)//2 - first.private
            self.assertEqual(prior, q//4)
            self.assertEqual((q-fourth.share)//2-fourth.private, q//4)
            self.assertEqual(clock.due(first), q//4)
            self.assertTrue(fourth.done and not first.done)

    def test_requote_parked_zero(self):
        c = Clock(3, 94)
        a, b = c.expose(0, 0), c.expose(1, 1)
        c.advance(a, b)
        h = c.expose(0, 1)
        c.advance(h, c.expose(1, 1))
        c.advance(c.expose(0, 1), c.expose(1, 0))
        c.advance(h, c.expose(1, 1))
        self.assertEqual(c.due(h), 9)
        last = c.expose(0, 1), c.expose(1, 0)
        self.assertEqual(c.step(*last).activations, 1)
        self.assertEqual(c.due(h), 0)
        self.assertEqual(c.step(*last).deliveries, 1)
        self.assertEqual((h.done, h.private, c.due(h)), (False, 14, 9))

    def test_unclipped_discount_certificate(self):
        class Unclipped(Clock):
            def mass(self, head):
                return self.q - head.share

        for policy in (Unclipped, Clock):
            c = policy(2, 103)
            copies = {}
            tape = []
            for label in "cb bc CB BB Ba aA Aa aC AC".split():
                pair = []
                for side, code in enumerate(label):
                    if (side, code) not in copies:
                        copies[side, code] = c.expose(side, code.lower())
                    pair.append(copies[side, code])
                while True:
                    event = c.step(*pair)
                    tape.append((event, *pair))
                    if event.deliveries:
                        break
            inside = copies[0, "a"]
            outside = copies[0, "A"]
            self.assertTrue(inside.done and outside.done)
            self.assertEqual((inside.share, outside.share), (100, 3))
            # Signed delivery credit of this one position in ticks, a + b sqrt(2).
            z = [0, 0]
            for e, x, y in tape:
                if x not in (inside, outside):
                    continue
                owner = None
                if e.reserves == 3:
                    i, j = x.position.edge, y.position.edge
                    edge = i if i.parent is j else j
                    owner = edge.owner()
                if x is inside:
                    rate_r = not (e.reserves & 2) or owner is y.position.edge
                    z[int(rate_r)] -= e.ticks
                else:
                    rate_r = not (e.reserves & 1) or owner is x.position.edge
                    z[int(rate_r)] += e.ticks
            slack = exact.Rad(z[0] + 1 - 103, z[1] + 103)
            if policy is Unclipped:
                self.assertEqual((inside.private, outside.private), (3, 70))
                self.assertEqual(slack, exact.Rad(-99, 70))
                self.assertLess(slack, exact.ZERO)
            else:
                self.assertEqual((inside.private, outside.private), (0, 73))
                self.assertEqual(slack, exact.Rad(-99, 76))
                self.assertGreater(slack, exact.ZERO)

    def test_forest_owner(self):
        center, incoming, top = Edge(), [Edge() for _ in range(2048)], Edge()
        for x in incoming:
            x.attach(center, 1)
        center.attach(top, 1024)
        for x in incoming[::2]:
            self.assertEqual(x.activate(), 1)
        self.assertEqual(center.activate(), 2048)
        self.assertEqual(top.activate(), 0)
        for x in incoming[1::2]:
            self.assertEqual(x.activate(), 0)
        for i, x in enumerate(incoming):
            self.assertIs(x.owner(), center if i % 2 else x)
        self.assertIs(center.owner(), center)
        with self.assertRaises(ValueError):
            center.activate()

    def test_square_chains(self):
        # Every terminal here can have separate, synchronously paid two-position entrances.
        for r in (2, 3, 4, 5, 7):
            cap, q = r*r, r**8
            c = Clock(cap, q)

            def fresh(side):
                return c.expose(side, object())

            def race(side, key, opponent):
                x = c.expose(side, key)
                c.advance(*order((x, opponent), side))
                self.assertTrue(x.done)
                return x.private

            c.advance(c.expose(0, 0), fresh(1))
            active = c.expose(1, 1)
            self.assertEqual(race(0, 0, active), q//r)
            f = Fraction(r-1, r)
            for i in range(1, 8):
                side = i % 2
                self.assertEqual(active.position.reserve, f*q)
                self.assertEqual(f.denominator, r**i)
                c.advance(*order((active, fresh(1-side)), side))
                self.assertTrue(active.done)
                for _ in range(cap-r):
                    self.assertEqual(race(side, i, fresh(1-side)), q//r)
                self.assertEqual(active.position.edge.claimed, f*q)
                rem = (r-1)*f
                for _ in range(int(rem)):
                    self.assertEqual(race(side, i, fresh(1-side)), 0)
                active = c.expose(1-side, i+1)
                f = (r-1 + rem % 1)/r
                self.assertEqual(race(side, i, active), (1-f)*q)

    def test_two_chain_and_adversarial_precision(self):
        def run(left, right):
            while True:
                event = exact.step(left, right)
                if event.deliveries:
                    return event.deliveries
        current = exact.Cell()
        run((current, 0), (exact.Cell(), 0))
        gap = exact.ONE - exact.W
        approximate = 1.
        w = sqrt(2)-1
        first_false_tie = None
        for j in range(1, 129):
            side = (j-1) % 2
            child = exact.Cell()
            ready = run(*order(((current, 1), (child, 0)), side))
            self.assertEqual(ready, 1 << side)
            gap = gap.discounted()
            expected = exact.W + gap
            self.assertEqual(child.reserve, expected)
            self.assertGreater(expected, exact.W)
            self.assertEqual(expected.h, j-1)
            approximate = (1 - sqrt(2)/2)*(1+approximate)
            if approximate == w and first_false_tie is None:
                first_false_tie = j
            if j in (29, 30):
                # Branch into a comparison with a fresh full-overlap repeat.
                anchor, branch = exact.Cell(), deepcopy(child)
                run((anchor, 0), (exact.Cell(), 0))
                step = exact.step(*order(((anchor, 1), (branch, 0)), side))
                self.assertEqual(step.ticks, exact.W)
                self.assertEqual(step.deliveries, 1 << side)
                self.assertEqual(branch.reserve, gap)
                self.assertLessEqual(approximate, w)
            ready = run(*order(((exact.Cell(), 0), (child, 0)), side))
            self.assertEqual(ready, 1 << (1-side))
            self.assertEqual(child.edge.outgoing, expected)
            current = child
        self.assertEqual(first_false_tie, 29)
        self.assertLess(approximate, w)
        self.assertGreater(abs(expected.a).bit_length(), 150)


if __name__ == "__main__":
    unittest.main()
