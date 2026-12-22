"""A posteriori and one-step worst-case prices for unknown monotone fees."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction


def _positions(bits):
    while bits:
        bit = bits & -bits
        yield bit.bit_length()-1
        bits ^= bit


def _front(points, stats):
    ordered = sorted(points)
    kept = []
    for point in ordered:
        if not kept or point[1] < kept[-1][1]:
            kept.append(point)
    stats["relaxations"] += len(points)
    stats["nondominated"] += len(kept)
    stats["max_width"] = max(stats["max_width"], len(kept))
    return kept


@dataclass(frozen=True)
class Offer:
    ratio: Fraction
    profile: tuple[int, int]
    amount: int
    frontier: tuple[tuple[int, int], ...]


class ReleaseOrders:
    """Compress all partner-respecting schedules to their terminal words."""
    def __init__(self, demand):
        self.cells = tuple(demand.positions())
        index = {p: k for k, p in enumerate(self.cells)}
        self.closures = []
        self.exits = []
        self.predecessors = []
        first, second = {}, {}
        for k, (i, j) in enumerate(self.cells):
            previous = first.get(i, 0) | second.get(j, 0)
            self.predecessors.append(previous)
            closure = (1 << k) | previous
            self.closures.append(closure)
            first[i] = second[j] = closure
            self.exits.append((index[i, demand.rows[i][-1]], index[demand.cols[j][-1], j]))
        ends = set(v for pair in self.exits for v in pair)
        self.terminals = sum(1 << v for v in ends)
        self.full = (1 << len(self.cells))-1
        self.transitions = self._compile()
        self.stats = Counter(states=len(self.transitions),
                             arcs=sum(len(z) for z in self.transitions.values()))

    def _compile(self):
        frontier = {0}
        graph = {}
        while frontier:
            following = set()
            for mask in sorted(frontier):
                arcs = []
                for end in _positions(self.terminals & ~mask):
                    if not (self.predecessors[end] & self.terminals & ~mask):
                        after = mask | self.closures[end]
                        arcs.append((after, end))
                        following.add(after)
                graph[mask] = arcs
            frontier = following
        return graph

    def _prices(self, observed):
        """Release even prior growth at unknown terminal cells, with zero residue."""
        fees = [[0, 0, 0] for _ in self.cells]
        for k, cell in enumerate(self.cells):
            if cell not in observed:
                continue
            dr, dc, rr, rc = observed[cell]
            row, col = self.exits[k]
            if min(dr, dc, rr, rc) < 0 or (rr and row != k) or (rc and col != k):
                raise ValueError("invalid observation")
            fees[k][0] = dr+dc
            fees[row][1] += dr-rr
            fees[col][2] += dc-rc
        if any(min(row, col) < 0 for _, row, col in fees):
            raise ValueError("negative net refund")
        live = {0: 0}
        priced = {}
        for mask, arcs in self.transitions.items():
            priced[mask] = []
            for after, end in arcs:
                amount = live[mask]
                for k in _positions(after ^ mask):
                    amount += fees[k][0]
                    self.stats["growth_reads"] += 1
                balance = amount-fees[end][1]-fees[end][2]
                if live.setdefault(after, balance) != balance:
                    raise ArithmeticError("inconsistent refund")
                priced[mask].append((after, amount))
        return priced

    def _envelope(self, priced, k):
        """Return the offline peak and minimum exposed segment prices."""
        pending = {0: [(0, 0)]}
        exit_mask = sum(1 << e for e in set(self.exits[k]))
        for mask, arcs in priced.items():
            states = _front(pending.pop(mask), self.stats)
            if mask == self.full:
                return tuple(states)
            closed = bool(mask & exit_mask)
            for after, price in arcs:
                active = price if not closed and after & (1 << k) else 0
                dst = pending.setdefault(after, [])
                dst.extend((max(peak, price), max(overlap, active))
                           for peak, overlap in states)
        raise ArithmeticError("no terminal order")

    def tolls(self, observed):
        """Worst next charge relative to completed-input OPT for every legal move."""
        seen = 0
        live = 0
        for k, cell in enumerate(self.cells):
            if cell in observed:
                if self.predecessors[k] & ~seen:
                    raise ValueError("illegal observed prefix")
                seen |= 1 << k
        if seen.bit_count() != len(observed):
            raise ValueError("unknown observed cell")
        priced = self._prices(observed)
        for k in _positions(seen):
            dr, dc, rr, rc = observed[self.cells[k]]
            row, col = self.exits[k]
            live += (rr if seen & (1 << row) else dr)
            live += (rc if seen & (1 << col) else dc)
        results = {}
        for k in _positions(self.full ^ seen):
            if self.predecessors[k] & ~seen:
                continue
            options = []
            frontier = self._envelope(priced, k)
            for peak, overlap in frontier:
                if overlap > live:
                    continue
                ratio = Fraction(1)
                if live > overlap:
                    ratio += Fraction(live-overlap, peak)
                amount = peak-overlap if peak else 1
                options.append(Offer(ratio, (peak, overlap), amount, frontier))
            results[self.cells[k]] = max(options, key=lambda o: o.ratio)
        return results
