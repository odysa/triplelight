"""Execute the hub products by direct FIFO steps, independent of the pricing formulas."""

from collections import defaultdict, deque
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from . import role_terminal_cases as cases


class Cursor:
    def __init__(self, root):
        self.todo = deque([root])
        self.current = None
        self.seen = {root}
        self.literals = set()
        self.direct = set()

    @property
    def closed(self):
        return not self.todo and self.current is None

    def pay(self, graph, goals):
        if self.current is None:
            self.current = iter(graph[self.todo.popleft()])
        item = next(self.current, None)
        if item is None:
            self.current = None
            return 1
        self.literals.add(item)
        if item in goals:
            self.direct.add(item)
        if item not in self.seen:
            self.seen.add(item)
            self.todo.append(item)
        return 0

    def price(self, release):
        needed = 1 + len(self.direct)
        if release and self.closed:
            return needed
        return (needed + len(self.todo) + len(self.seen)
                + len(self.literals) + int(self.current is not None))


def simulate(rows, packet):
    lists = [defaultdict(list), defaultdict(list)]
    for s, p, t in rows:
        if p == 0:
            lists[0][s].append(t)
            lists[1][t].append(s)
    goals = [dict(packet[k]) for k in ("right", "left")]
    base = 4*sum(map(len, goals))
    peaks = [base, base]
    events = [0, 0]
    columns = {}
    mass = ends = pairs = 0

    def observe():
        for release in (False, True):
            charge = base + f.price(release) + sum(c.price(release) for c in columns.values())
            peaks[release] = max(peaks[release], charge)

    for source, a in packet["left"]:
        f = Cursor(source)
        observe()
        for target, b in packet["right"]:
            hit = target in f.direct
            if not hit and not f.closed:
                if target not in columns:
                    columns[target] = Cursor(target)
                    observe()
                r = columns[target]
                hit = source in r.direct
                while not (hit or f.closed or r.closed):
                    for side, cursor in enumerate((f, r)):
                        events[side] += 1
                        ends += cursor.pay(lists[side], goals[side])
                        observe()
                    hit = (target in f.direct or source in r.direct
                           or not f.literals.isdisjoint(r.literals))
            if hit:
                pairs += 1
                mass += a*b
    return dict(old=peaks[0], released=peaks[1], events=events, pairs=pairs, mass=mass, ends=ends)


class Terminal(TestCase):
    def test_grid(self):
        for n in range(2, 17):
            for m in range(1, 17):
                for b in (False, True):
                    with self.subTest(n=n, m=m, positive=b):
                        result = simulate(*cases.fixture(n, m, b))
                        self.assertEqual(result, cases.prices(n, m, b))

    def test_frozen_inputs(self):
        packet = Path("bench/results/role-prefix-panels/terminal-cases.json")
        with TemporaryDirectory() as folder:
            self.assertEqual(cases.save(Path(folder)/"separate"), json.loads(packet.read_bytes()))
