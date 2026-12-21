"""Two-color directed cut for acyclic native projections and a bounded search for mutable overreads."""

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import accumulate
from pathlib import Path
import sys

from duplex_inputs import require
from duplex_paths import conflicts, legal
from demand_model import REFERENCE
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crj"))
from oracle.cut import minimum_cut


@dataclass(frozen=True)
class Cut:
    gain: int
    chosen: tuple
    nodes: int
    arcs: int


def floor_widths(pair, role, fixed, billed=()):
    """A variable frame can shrink to a descriptor until certified inline."""
    other = 1 - role
    return [REFERENCE if j in pair[other].offers and fixed.get((other, j)) is not False
            and (other, j) not in billed else n
            for j, n in enumerate(pair[role].lengths)]


def credits(pair, billed):
    """Upper credit for shrinking any incidental, unrequired gap rank in the opposite stream."""
    allowances = dict.fromkeys(billed, 0)
    for role, case in enumerate(pair):
        ranks = [j for r, j in billed if r != role]
        if not ranks:
            continue
        minimum = list(accumulate(floor_widths(pair, role, {}), initial=0))
        for query, weight in case.queries:
            pool = sorted({d for i in query if i in case.offers for d in case.offers[i]})
            for j in ranks:
                left, right = bisect_left(pool, j), bisect_right(pool, j)
                if left > 0 and right < len(pool):
                    gap = minimum[pool[right]] - minimum[pool[left - 1] + 1]
                    saving = min(case.lengths[j] - REFERENCE, max(0, case.limits.call - gap))
                    allowances[1 - role, j] += weight * saving
    return allowances


def scan(pair, chosen, mode="raw", fixed=None, allowances=None):
    """Reprice a feasible mixed layout. Return possible branch positions, weighted by excess gap cost."""
    require(legal(pair, chosen), "descriptor chain")
    require(mode in ("typed", "raw", "floor"), "unknown overread permission")
    fixed = fixed or {}
    allowances = allowances or {}
    gain = sum(bonus for (r, i), bonus in allowances.items() if i in chosen[r])
    split = Counter()
    for role, case in enumerate(pair):
        charges = case.limits.call
        other = chosen[1 - role]
        lower = floor_widths(pair, role, fixed, allowances)
        actual = list(accumulate((REFERENCE if i in other else width for i, width in enumerate(case.lengths)),
                                 initial=0))
        floor = list(accumulate(lower, initial=0))
        markers = list(accumulate((int(i in other) for i in range(len(case.lengths))), initial=0))
        gain += sum(case.reward[i] for i in chosen[role])
        for ranks, weight in case.queries:
            required = sorted({d for i in ranks if i in chosen[role] for d in case.offers[i]})
            previous = None
            for j in required:
                gap = charges
                if previous is not None:
                    a = previous + 1
                    physical = min(charges, actual[j] - actual[a])
                    if mode == "typed":
                        gap = charges if markers[j] > markers[a] else physical
                    elif mode == "raw":
                        gap = physical
                    else:
                        gap = min(charges, floor[j] - floor[a])
                        require(gap <= physical or allowances, "overread lower bound")
                        if not allowances and gap < physical:
                            for d in range(a, j):
                                if lower[d] < case.lengths[d] and d not in other:
                                    split[1 - role, d] += weight * (physical - gap)
                gain -= weight * (gap + case.lengths[j])
                previous = j
    return gain, split


class Network:
    """Role zero activates source-side vertices. Role one activates sink-side vertices."""

    def __init__(self, pair, allowances=None):
        self.pair = pair
        self.allowances = allowances or {}
        self.n = 2
        self.arcs = []
        self.vertex = {}
        self.total = sum(sum(case.reward.values()) for case in pair) + sum(self.allowances.values())
        # Forced selections can cost more than all rewards. Any consistent assignment
        # can still choose one native read per requested descriptor.
        direct = sum(case.load[i] * (case.payload[i] + case.limits.call)
                     for case in pair for i in case.offers)
        self.hard = self.total + direct + 1
        for role, case in enumerate(pair):
            for i in sorted(case.offers):
                self.vertex[role, i] = self.new()
                self.arc(role, role, self.vertex[role, i], case.reward[i] + self.allowances.get((role, i), 0))
        for i, j in conflicts(pair):
            self.arc(0, self.vertex[0, i], self.vertex[1, j], self.hard)

    def new(self):
        self.n += 1
        return self.n - 1

    def arc(self, role, a, b, capacity):
        if capacity:
            self.arcs.append((b, a, capacity) if role else (a, b, capacity))

    def demand(self, role, ranked, weight, widths, offsets, typed):
        case, other = self.pair[role], self.pair[1 - role]
        call = case.limits.call
        required = sorted({j for i in ranked for j in case.offers[i]})
        listed = set(required)
        if typed:
            # A native-only read cannot cross a descriptor. Include every switchable blocker
            # inside a gap short enough to bridge, even if no request directly names it.
            for left, right in zip(required, required[1:]):
                if offsets[right] - offsets[left + 1] < call:
                    listed.update(j for j in range(left + 1, right) if j in other.offers)
        previous = None
        endpoints = {}
        for j in sorted(listed):
            current = self.new()
            gap = call
            if previous is not None:
                left, node = previous
                gap = min(call, offsets[j] - offsets[left + 1])
                self.arc(role, current, node, weight * (call - gap))
            self.arc(role, current, 1 - role, weight * (widths[j] + gap))
            previous = j, current
            if typed and j in other.offers:
                self.arc(role, current, self.vertex[1 - role, j], self.hard)
            if widths[j] == case.lengths[j]:
                endpoints[j] = current
            else:
                # An actual donor must be native even if a speculative gap might shrink.
                mandatory = endpoints[j] = self.new()
                self.arc(role, mandatory, current, self.hard)
                self.arc(role, mandatory, 1 - role, weight * (case.lengths[j] - widths[j]))
        for i in ranked:
            for j in case.offers[i]:
                self.arc(role, self.vertex[role, i], endpoints[j], self.hard)

    def solve(self, mode, fixed):
        require(mode in ("typed", "floor"), "unknown network")
        require(not self.allowances or (mode == "floor" and not fixed), "credits only support a root bound")
        for (role, i), active in fixed.items():
            node = self.vertex[role, i]
            a, b = (role, node) if active else (node, 1 - role)
            self.arc(role, a, b, self.hard)
        for role, case in enumerate(self.pair):
            widths = case.lengths if mode == "typed" else floor_widths(self.pair, role, fixed, self.allowances)
            offsets = list(accumulate(widths, initial=0))
            for ranks, weight in case.queries:
                eligible = [i for i in ranks if i in case.offers]
                if eligible:
                    self.demand(role, eligible, weight, widths, offsets, mode == "typed")
        value, side = minimum_cut(self.n, self.arcs)
        chosen = tuple(frozenset(i for i in case.offers if (self.vertex[role, i] in side) != bool(role))
                       for role, case in enumerate(self.pair))
        require(legal(self.pair, chosen) and all((i in chosen[r]) == active for (r, i), active in fixed.items()),
                "cut violated a hard constraint")
        result = Cut(self.total - value, chosen, self.n, len(self.arcs))
        direct, split = scan(self.pair, chosen, mode, fixed, self.allowances)
        require(direct == result.gain, "cut differs from direct physical price")
        return result, split


def optimize(pair, budget=31):
    """Best-bound binary splitting. A nonzero remaining gap is retained explicitly."""
    require(type(budget) is int and budget >= 1, "positive branching budget required")
    typed, _ = Network(pair).solve("typed", {})
    best = scan(pair, typed.chosen)[0]
    winning = typed.chosen
    pending = []
    history = []
    nodes = arcs = 0

    def solve(fixed):
        nonlocal best, winning, nodes, arcs
        projected = tuple(frozenset(i for (r, i), enabled in fixed.items() if r == role and enabled)
                          for role in (0, 1))
        if not legal(pair, projected):
            return None
        bound, split = Network(pair).solve("floor", fixed)
        actual = scan(pair, bound.chosen)[0]
        nodes += bound.nodes
        arcs += bound.arcs
        require(actual <= bound.gain and bool(split) == (actual < bound.gain), "invalid gap witness")
        if actual > best:
            winning, best = bound.chosen, actual
        branch = None
        if bound.gain > best:
            branch = min(split, key=lambda key: (-split[key], key))
            require(branch not in fixed, "repeated branch")
            heappush(pending, (-bound.gain, len(history), branch, fixed))
        history.append([len(fixed), bound.gain, actual, branch])
        return bound

    initial = solve({})
    while pending and -pending[0][0] > best and len(history) + 2 <= budget:
        _, _, key, fixed = heappop(pending)
        for active in (False, True):
            solve(fixed | {key: active})
    ceiling = max(best, -pending[0][0] if pending else best)
    require(typed.gain <= best <= ceiling <= initial.gain, "invalid branch certificate")
    return typed, initial, winning, dict(best=best, upper=ceiling, gap=ceiling-best,
                                        cuts=len(history), nodes=nodes, arcs=arcs, history=history)
