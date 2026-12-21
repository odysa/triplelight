"""Independent staircase replay, complete residual cuts and adverse traces."""
from collections import Counter
from itertools import product
import csv
import json
from pathlib import Path

from ..oracle.cut import Certificate, minimum
from .center_cases import matrix
from .debt_bfs import PLANS, solve
from .debt_panel import generated
from .rectangle_checks import _staircase
from .walks import Snapshot


def _depth(view):
    return tuple(t.depth for axis in view.axes for t in axis)


def _clip(cert, x, y, upper=None):
    points = [(max(0, i-x), max(0, j-y)) for i, j in cert.points]
    if upper:
        a, b = upper
        points = [(min(i, a), min(j, b)) for i, j in points]
    return Certificate.witnesses(points[-1][0], points[0][1], points[1:-1])


class _Trace:
    """Build every ordinary cut from exact demand staircases before the test."""
    def __init__(self, graph, left, right, inverse=False):
        self.n, self.m = len(left), len(right)
        width = min(self.n, self.m)
        self.pairs = list(product(range(self.n), range(self.n, self.n+self.m)))
        self.diagonal = tuple((i, i+self.n) for i in range(width))
        self.rules = {k: _staircase(graph, set(), s, t, True, inverse, "meeting")
                      for k, (s, t) in zip(self.pairs, product(left, right), strict=True)}
        self.opt = minimum(self.rules).cost
        self.cuts = []
        self.cache = {}
        self.truncated = {}
        now = [int(i < width) for n in (self.n, self.m) for i in range(n)]
        self.cuts.append(tuple(now))
        for i, j in self.pairs:
            while not self.rules[i, j].decided(now[i], now[j]):
                now[i] += 1
                now[j] += 1
            self.cuts.append(tuple(now))
        self.base = sum(self.cuts[-1])
        closure = graph.closure(left, True, inverse)
        self.scalar = sum(left[s]*right[t] for s, t in product(left, right) if t in closure[s])

    def residual(self, state):
        if state not in self.cache:
            shifted = {k: _clip(cert, state[k[0]], state[k[1]]) for k, cert in self.rules.items()}
            self.cache[state] = minimum(shifted).cost
        return self.cache[state]

    def pending(self, state):
        return [not self.rules[i, j].decided(state[i], state[j]) for i, j in self.diagonal]

    def excess(self, u, q):
        if (u, q) in self.truncated:
            return self.truncated[u, q]
        shifted = {(i, j): _clip(cert, u[i], u[j], (q[i]-u[i], q[j]-u[j]))
                   for (i, j), cert in self.rules.items()}
        optimum = minimum(shifted).cost
        # Explicit token graph, independent of the clipped cut.
        neighbors = {}
        for (i, j), rule in self.rules.items():
            for x in range(u[i]+1, q[i]+1):
                for y in range(u[j]+1, q[j]+1):
                    if not rule.decided(x-1, y-1):
                        neighbors.setdefault((i, x), []).append((j, y))
        used = {}

        def extend(left, seen):
            for right in neighbors[left]:
                if right in seen:
                    continue
                seen.add(right)
                if right not in used or extend(used[right], seen):
                    used[right] = left
                    return True
            return False

        for left in neighbors:
            extend(left, set())
        if len(used) != optimum:
            raise ArithmeticError("truncated min-cut differs from token matching")
        self.truncated[u, q] = optimum
        return optimum

    def tags(self, control, q, u):
        hits = [0] * len(control.view.tags)
        for shadow in control.history.shadow.axes:
            for tape in shadow:
                first, ids = tape.labels
                for label in ids[:tape.depth-first]:
                    hits[label] += 1
        credit = control.log["opening"] + 2 * hits.count(2)
        if credit != control.history.shadow.covered or bytearray(v % 2 for v in hits) != control.view.tags:
            raise ArithmeticError("wrong per-token interleaving")
        best = 2 * (sum(u) + self.excess(u, q)) - sum(q)
        if not 2*sum(u)-sum(q) <= credit <= best <= sum(u):
            raise ArithmeticError("invalid excess matching")
        self.max_credit = max(self.max_credit, best)
        self.totals.update(tag_cuts=1, split=credit < sum(u), matched_more=best > credit,
                           tagged_better=credit > 2*sum(u)-sum(q))

    def checkpoint(self, control, position, lower):
        self.totals["checkpoints"] += 1
        q, d = _depth(control.view), self.cuts[position]
        diff = sum(abs(x-y) for x, y in zip(q, d, strict=True))
        if diff > control.debt or control.debt > control.room or sum(q) != control.view.paid:
            raise ArithmeticError(("bad debt", control.plan, position, q, d, control.debt))
        self.max_lower = max(lower, self.max_lower)
        if not control.meter:
            return
        meter = control.meter
        if meter.pending != self.pending(q) or meter.count > self.residual(q):
            raise ArithmeticError("incorrect physical diagonal")
        if control.history:
            replay = control.history
            u = _depth(replay.shadow)
            i = replay.position
            if replay.waiting != (i < position) or any(x > y for x, y in zip(u, q)):
                raise ArithmeticError("hidden tape access")
            expected = list(self.cuts[i])
            if replay.waiting:
                a, b = self.pairs[i]
                rounds = min(q[a] - expected[a], q[b] - expected[b])
                self.totals["blocked_checkpoints"] += 1
                self.totals["within_cell"] += rounds > 0
                expected[a] += rounds
                expected[b] += rounds
                if rounds < 0 or expected[a] >= self.cuts[i+1][a]:
                    raise ArithmeticError("replay could have proceeded")
                if diff == sum(q)-sum(u):
                    self.totals["tight_partial"] += 1
            if tuple(expected) != u or sum(u) != replay.shadow.paid or meter.remaining != self.pending(u):
                raise ArithmeticError(("wrong partial cut", u, expected))
            if meter.shadow > self.residual(u):
                raise ArithmeticError("incorrect shadow diagonal")
            if control.plan == "tagged":
                self.tags(control, q, u)
            if meter.crossing:
                if not meter.shadow <= meter.quote <= self.residual(u):
                    raise ArithmeticError("invalid unpaid crossing")
                for k, (a, b) in enumerate(self.diagonal):
                    if meter.remaining[k]:
                        x, y = meter.last[k]
                        if self.rules[a, b].decided(x, y) or x > q[a] or y > q[b]:
                            raise ArithmeticError("false missing proof")
                self.totals["strict_crossing"] += meter.quote > meter.shadow
            if self.saved is not None:
                self.saved.append(dict(next=position, replay_next=i, debt=control.debt,
                                       allowance=control.room, lower=lower, distance=diff,
                                       ordinary=d, replay=u, actual=q))

    def check(self, graph, left, right, totals, *, inverse=False, backward=False, capture=False):
        self.totals = totals
        output = {}
        for plan in PLANS:
            self.max_lower = 0
            self.max_credit = 0
            self.saved = [] if capture and plan == "prices" else None
            trial = solve(graph, left, right, plan=plan, inverse=inverse, backward=backward,
                          audit=self.checkpoint)
            paid = trial["paid"]
            low, high = sorted((self.base, paid))
            if (trial["count"] != self.scalar or not self.opt <= paid <= 2*self.opt
                    or high > 2*low - self.max_credit
                    or low < self.max_lower or 5*high > 6*low or plan == "probe" and paid != self.base):
                raise ArithmeticError(("wrong price", plan, trial, self.max_lower))
            totals.update(runs=1, increased=paid > self.base, decreased=paid < self.base)
            output[plan] = paid
            if self.saved is not None:
                output["trace"] = self.saved
        return output


def tiny():
    totals = Counter()
    for mask in range(512):
        graph = matrix(3, mask)
        # Empty keys left and right pad the opening to exercise insertions.
        left = {0: 7, 1: 2, 2: 3, 3: 5, 4: 1}
        right = {0: 5, 1: 1, 2: 2, 3: 3}
        for inverse in (False, True):
            a, b = (right, left) if inverse else (left, right)
            reference = _Trace(graph, a, b, inverse)
            for backward in (False, True):
                reference.check(graph, a, b, totals, inverse=inverse, backward=backward)
            totals["residual_cuts"] += len(reference.cache)
            totals["truncated_cuts"] += len(reference.truncated)
    return totals


def sampled():
    totals = Counter()
    for graph, left, right in generated(512):
        reference = _Trace(graph, left, right)
        reference.check(graph, left, right, totals)
        totals["residual_cuts"] += len(reference.cache)
        totals["truncated_cuts"] += len(reference.truncated)
    return totals


def _unsafe(data, backward):
    """Give a quarter of every fully replayed cut without accounting for split rounds."""
    graph, left, right = data
    reference = _Trace(graph, left, right)
    point = list(reference.cuts[1])
    room, debt, schedule = sum(point)//4, 0, []
    for i in range(1, len(reference.pairs)):
        while True:
            d = reference.cuts[i]
            if all(x <= y for x, y in zip(d, point, strict=True)):
                debt = sum(point)-sum(d)
                room = max(room, sum(d)//4)
            if debt + 2 > room:
                break
            indices = range(1, len(reference.diagonal))
            next_cell = None
            for rank in reversed(indices) if backward else indices:
                f, r = reference.diagonal[rank]
                if rank*(reference.m+1) > i and not reference.rules[f, r].decided(point[f], point[r]):
                    next_cell = rank, f, r
                    break
            if next_cell is None:
                break
            rank, f, r = next_cell
            schedule.append([i, rank, sum(d), sum(point), debt, room])
            point[f] += 1
            point[r] += 1
            debt += 2
        f, r = reference.pairs[i]
        while not reference.rules[f, r].decided(point[f], point[r]):
            point[f] += 1
            point[r] += 1
    if 5*sum(point) <= 6*reference.base:
        raise ArithmeticError("expected invalid allowance")
    checked = reference.check(*data, Counter(), backward=backward)
    return dict(oracle=reference.opt, actual=sum(point), scalar=reference.scalar,
                schedule=schedule, checked=checked)


def unsafe():
    # Small acyclic construction, then the first discovered random
    # violation (seed 7, index 116858, descending proposal order).
    edges = [(3, 15), (4, 1), (4, 2), (2, 10), (1, 12), (2, 12), (5, 4), (5, 12), (6, 2)]
    small = Snapshot(range(1, 16), edges), dict.fromkeys(range(3, 9), 1), dict.fromkeys(range(9, 15), 1)
    arcs = [(0, 9), (1, 0), (1, 1), (2, 2), (2, 3), (2, 8), (4, 10), (5, 3),
            (6, 0), (7, 6), (7, 10), (8, 0), (8, 2), (8, 4), (9, 2)]
    found = (Snapshot(range(11), arcs), dict.fromkeys((1, 3, 5, 6, 7, 8), 1),
             dict.fromkeys((0, 3, 5, 7, 9, 10), 1))
    return dict(small=_unsafe(small, False), discovered=_unsafe(found, True))


def ledger():
    results = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    totals = {p: Counter() for p in PLANS}
    examples, saved = {}, {}
    with (results / "debt-random.tsv").open() as stream:
        for i, raw in enumerate(csv.DictReader(stream, delimiter="\t")):
            row = {k: int(v) for k, v in raw.items()}
            if row["index"] != i:
                raise ArithmeticError("missing random case")
            for plan in PLANS:
                value = row[plan]
                totals[plan].update(events=value, saved=value < row["probe"], lost=value > row["probe"],
                                    beats_fixed=value < row["fixed"], loses_fixed=value > row["fixed"],
                                    beats_combined=value < row["combined"],
                                    loses_combined=value > row["combined"])
            for name, test in (
                ("partial_win", row["partial_refund"] and row["prices"] < row["checkpoint"]),
                ("partial_loss", row["partial_refund"] and row["prices"] > row["checkpoint"]),
                ("wins_fixed", row["prices"] < row["fixed"]),
                ("loses_fixed", row["prices"] > row["fixed"]),
                ("crossing_win", row["prices"] < row["combined"]),
                ("crossing_loss", row["prices"] > row["combined"]),
                ("tag_win", row["tagged"] < row["untagged"]),
                ("tag_loss", row["tagged"] > row["untagged"]),
            ):
                if test and name not in examples:
                    examples[name] = i
                    saved[i] = {k: row[k] for k in PLANS}
    traces, counts = {}, Counter()
    for i, (graph, left, right) in enumerate(generated(max(saved)+1)):
        if i in saved:
            reference = _Trace(graph, left, right)
            result = reference.check(graph, left, right, counts, capture=True)
            if saved[i] != {k: result[k] for k in PLANS}:
                raise ArithmeticError("witness changed")
            traces[i] = result
    return dict(totals=totals, examples=examples, traces=traces)


if __name__ == "__main__":
    print(json.dumps(dict(unsafe=unsafe(), tiny=tiny(), sampled=sampled(), ledger=ledger()),
                     indent=2, sort_keys=True))
