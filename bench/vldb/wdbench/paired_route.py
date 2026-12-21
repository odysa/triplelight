"""Price a cold set of native prefix reads, including bounded calls and overreads."""
from bisect import bisect_right
from dataclasses import dataclass
from itertools import pairwise, product
from pathlib import Path
import sys

from audit_pack import require

sys.path.append(str(Path(__file__).resolve().parents[1] / "crj"))
from oracle.cut import minimum_cut

CAP = 256 << 10


@dataclass(frozen=True)
class Cost:
    payload: int = 0
    calls: int = 0

    def __add__(self, other):
        return Cost(self.payload + other.payload, self.calls + other.calls)

    def score(self, call):
        return self.payload + call * self.calls


def merge(spans):
    ordered = []
    for a, b in sorted(spans):
        require(0 <= a <= b, "reversed native span")
        if a == b:
            continue
        if ordered and ordered[-1][1] >= a:
            a, previous = ordered.pop()
            b = max(b, previous)
        ordered.append((a, b))
    return tuple(ordered)


class Native:
    """Shortest partition of the required runs. One call cannot split a frame."""

    def __init__(self, offsets, cap=CAP):
        self.offsets = offsets
        self.cap = cap
        self.windows = {}

    def contiguous(self, a, b):
        if (a, b) in self.windows:
            return self.windows[a, b]
        pos, used = a, 0
        if self.cap is None:
            used = 1
        else:
            while pos < b:
                upper = bisect_right(self.offsets, self.offsets[pos] + self.cap, pos, b + 1) - 1
                require(upper > pos, "one frame exceeds the read cap")
                pos = upper
                used += 1
        cost = Cost(self.offsets[b] - self.offsets[a], used)
        self.windows[a, b] = cost
        return cost

    def quote(self, spans, call):
        runs = merge(spans)
        best = [Cost()]
        for i, (_, stop) in enumerate(runs):
            alternatives = []
            for j in range(i, -1, -1):
                start = runs[j][0]
                alternatives.append(best[j] + self.contiguous(start, stop))
                if j and self.offsets[start] - self.offsets[runs[j - 1][1]] > call:
                    break
            best.append(min(alternatives, key=lambda x: (x.score(call), x.payload)))
        return best[-1]


def alternatives(keys, forced, tables, trimmed):
    pos, osp = tables
    requests = [(pos[p, o].span(trimmed), osp[o,].span(trimmed)) for p, o in keys]
    mandatory = [osp[k].span(trimmed) for k in forced]
    return requests, mandatory


def strategies(indices, requests, mandatory, call):
    """Compare independent predictions, aggregating all selected physical reads afterward."""
    left, right = indices

    def cost(wildcard):
        pos = [p for p, o in requests if o not in wildcard]
        return left.quote(pos, call) + right.quote([*mandatory, *wildcard], call)

    def prefer(pos, osp):
        return left.quote(pos, call).score(call) > right.quote([osp], call).score(call)

    # Identical physical OSP spans can be read once, also for distinct objects.
    choices = sorted({o for _, o in requests})
    each = {o for p, o in requests if prefer([p], o)}
    grouped = {o for o in choices if o in mandatory or prefer([p for p, t in requests if t == o], o)}
    require(len(choices) <= 4, "assignment bound changed")
    candidates = []
    for bits in product((False, True), repeat=len(choices)):
        selected = [o for bit, o in zip(bits, choices) if bit]
        candidates.append(cost(selected))
    return dict(pos=cost([]), osp=cost(choices), separate=cost(each), grouped=cost(grouped),
                joint=min(candidates, key=lambda x: (x.score(call), x.payload)))


def lower(axes, requests, mandatory, call):
    """Uncapped optimum on endpoint cells, independent of the number of intervening ranks."""
    nodes = 2 + len(requests)
    paid, implications = [], []
    for role, offsets in enumerate(axes):
        ends = {v for pair in requests for v in pair[role]}
        if role:
            ends.update(v for span in mandatory for v in span)
        previous = role
        for x, y in pairwise(sorted(ends)):
            width = offsets[y] - offsets[x]
            node = nodes
            nodes += 1
            if role:
                paid.extend([(node, 1, width), (node, previous, call)])
                if any(a <= x and y <= b for a, b in mandatory):
                    implications.append((0, node))
            else:
                paid.extend([(0, node, width), (previous, node, call)])
            for pivot, choices in enumerate(requests, 2):
                a, b = choices[role]
                if a <= x and y <= b:
                    implications.append((pivot, node) if role else (node, pivot))
            previous = node
    hard = 1 + sum(w for _, _, w in paid)
    arcs = paid + [(u, v, hard) for u, v in implications]
    return minimum_cut(nodes, arcs)[0]
