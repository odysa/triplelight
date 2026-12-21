"""Intersect individual read-optimum closures, then minimize the stored bytes of one shared layout."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import sys

from route_layout import REFERENCE, require
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crj"))
from oracle.cut import minimum_cut, residual_cut


def closure(graph, starts):
    seen = set(starts)
    stack = list(seen)
    while stack:
        i = stack.pop()
        for j in graph[i]:
            if j not in seen:
                seen.add(j)
                stack.append(j)
    return seen


def eliminate(residual, inputs, outputs, waived, option):
    """Project ordinary implications and missing-map obligations through one residual."""
    reverse = [[] for _ in residual]
    for i, edges in enumerate(residual):
        for j in edges:
            reverse[j].append(i)
    positive = closure(residual, [0])
    negative = closure(reverse, [1])
    require(not positive.intersection(negative), "uncut local flow")
    outgoing = defaultdict(set)
    for local, target in outputs:
        outgoing[local].add(target)

    def targets(active):
        return {target for v in active for target in outgoing.get(v, ())}

    # A missing POS lookup can use the native object scan instead. Every
    # additional implication ends at the same vertex, so a simple path
    # through this residual uses at most one such additional edge.
    optional = dict(waived)
    fallback = ({1} if option in negative else targets(closure(residual, [option]))) if optional else set()
    hard, clauses = set(), set()

    def project(source, active):
        hard.update((source, t) for t in targets(active) if t != source)
        if option in active or option in positive:
            return
        for vertex in optional.keys() & active:
            m = optional[vertex]
            for target in fallback:
                if source == target or source == m:
                    continue
                if target in (1, m):
                    hard.add((source, m))
                else:
                    clauses.add((source, target, m))

    project(0, positive)
    for source, local in inputs:
        if local in negative:
            hard.add((source, 1))
        elif (outgoing or optional) and local not in positive:
            project(source, closure(residual, [local]))
    return frozenset(hard), frozenset(clauses)


@dataclass(frozen=True)
class Placement:
    omitted: frozenset
    mappings: frozenset
    savings: int


@dataclass(frozen=True)
class Local:
    price: int
    implications: frozenset
    conditional: frozenset
    vertices: int
    arcs: int
    native: frozenset
    wildcard: bool


class Design:
    """Only omission and mapping decisions outlive the local routing problem."""

    def __init__(self, layout, *, shortcuts=True):
        self.layout = layout
        self.shortcuts = shortcuts
        self.omit = {key: 2 + i for i, key in enumerate(layout.keys)}
        self.maps = {key: len(self.omit) + self.omit[key] for key in layout.keys}
        self.nodes = len(self.omit) + len(self.maps) + 2

    def ports(self, nodes, requested, wildcard):
        inputs, outputs, waived = [], [], []
        for key, v in nodes.items():
            if key not in self.omit:
                continue
            r, i = key
            x = self.omit[key]
            if r == 0:
                inputs.append((x, v))
            else:
                outputs.append((v, x))
            if self.shortcuts and i in requested[r]:
                m = self.maps[key]
                if r == 0:
                    (waived if wildcard else outputs).append((v, m))
                else:
                    inputs.append((m, v))
        return inputs, outputs, waived

    def directory(self, mappings):
        """A charged page contains a 256-bit availability bitmap and an eight-byte prefix count."""
        return sum(self._header(r) for r in {key[0] for key in mappings})

    def _header(self, role):
        return 40 * ((len(self.layout.lengths[role]) + 255) // 256)

    def _candidate(self, implications, keep_all, fixed_table, indexed):
        arcs = []
        hard = set(implications)
        reservoir = 0
        for (r, i), x in self.omit.items():
            width = self.layout.lengths[r][i]
            reservoir += width
            arcs.append((x, r, width) if r else (r, x, width))
            if keep_all:
                hard.add((0, x) if r else (x, 1))
            m = self.maps[r, i]
            hard.add((m, x) if r else (x, m))
            arcs.append((0, m, REFERENCE) if r else (m, 1, REFERENCE))
            if indexed:
                page = self.nodes + r
                hard.add((page, m) if r else (m, page))
            if fixed_table:
                hard.add((m, 1) if r else (0, m))
            if r == 0:
                for j in self.layout.offers[r][i]:
                    if (1, j) in self.omit:
                        hard.add((x, self.omit[1, j]))
        upper = reservoir + REFERENCE * len(self.maps)
        if indexed:
            for r in (0, 1):
                h = self.nodes + r
                upper += self._header(r)
                arcs.append((0, h, self._header(r)) if r else (h, 1, self._header(r)))
        arcs.extend((a, b, upper + 1) for a, b in sorted(hard))
        price, side = minimum_cut(self.nodes + 2 * indexed, arcs)
        if price > upper:
            return None
        require(all(a not in side or b in side for a, b in hard), "no pointwise layout")
        dropped = frozenset(k for k, v in self.omit.items() if (v in side) != bool(k[0]))
        maps = frozenset(k for k, v in self.maps.items() if (v in side) != bool(k[0]))
        saved = sum(self.layout.lengths[r][i] for r, i in dropped) - REFERENCE * len(maps)
        if indexed:
            saved -= self.directory(maps)
        require(dropped <= maps and saved == reservoir - price,
                "inconsistent mapping bill")
        require(all((1 - r, j) not in dropped for r, i in dropped for j in self.layout.offers[r][i]),
                "omitted native donor")
        return Placement(dropped, maps, saved), side

    def place(self, hard, clauses, *, keep_all=False, fixed_table=False, indexed=False, limit=4095):
        """Maximize stored savings. Split only on a violated optional POS mapping."""
        obligations = defaultdict(set)
        for a, b, m in clauses:
            obligations[m].add((a, b))
        pending = [frozenset()]
        history = []
        best = None
        while pending:
            require(len(history) < limit, "unresolved placement branch")
            fixed = pending.pop()
            extra = {(0, m) if included else (m, 1) for m, included in fixed}
            for m, included in fixed:
                if not included:
                    extra.update(obligations[m])
            candidate = self._candidate(hard | extra, keep_all, fixed_table, indexed)
            if candidate is None:
                history.append([len(fixed), None, None])
                continue
            layout, side = candidate
            step = [len(fixed), layout.savings, None]
            history.append(step)
            if best is not None and layout.savings <= best.savings:
                continue
            for m, arcs in sorted(obligations.items()):
                if m not in side and any(a in side and b not in side for a, b in arcs):
                    step[2] = m
                    require(all(k != m for k, _ in fixed), "repeated split")
                    for keep in (True, False):
                        pending.append(fixed | {(m, keep)})
                    break
            else:
                best = layout
        require(best is not None, "missing all-native candidate")
        return best, history


def solve(design, probe, prices, placement=None):
    """Build one directional cut. Skipping POS is source-side and skipping OSP is sink-side."""
    layout, call, lookup = design.layout, prices.call, prices.lookup
    layout.check(probe)
    requested = tuple(map(set, probe.requested))
    wildcard = set(probe.wildcard)
    direct, controls = layout.controls(probe, call)
    hard = direct + 1
    nodes = {key: v for v, key in enumerate(layout.potential(probe, call), 2)}
    option = len(nodes) + 2 if wildcard else 1
    n = len(nodes) + 2 + int(bool(wildcard))
    arcs = []
    inputs, outputs, waived = design.ports(nodes, requested, wildcard)

    def arc(role, a, b, amount):
        if amount:
            arcs.append((b, a, amount) if role else (a, b, amount))

    for (r, i), v in nodes.items():
        before = r if i in layout.stripes[r] else nodes.get((r, i - 1), r)
        arc(r, r, v, layout.lengths[r][i])
        arc(r, before, v, call)
        if r and i in wildcard:
            arc(0, option, v, hard)
        if i not in requested[r]:
            continue
        waiver = 1 - r if r or not wildcard else option
        donors = layout.offers[r].get(i) if design.shortcuts else None
        arc(r, v, waiver, lookup if donors else hard)
        if donors:
            for j in donors:
                if r or not wildcard or j in wildcard:
                    arc(r, v, nodes[1 - r, j], hard)

    price, residual = residual_cut(n, arcs)
    require(price <= controls, "missed native or wildcard control")
    if placement is None:
        rules, clauses = eliminate(residual, inputs, outputs, waived, option)
        active = closure(residual, [0])
    else:
        side = {0}
        for key in nodes.keys() & design.omit.keys():
            if (key in placement.omitted) != bool(key[0]):
                side.add(design.omit[key])
            if (key in placement.mappings) != bool(key[0]):
                side.add(design.maps[key])
        active = closure(residual, [0, *(v for u, v in inputs if u in side)])
        if any(v in active and m not in side for v, m in waived):
            active.update(closure(residual, [option]))
        require(1 not in active and all(u not in active or v in side for u, v in outputs),
                "cannot extend global cut")
        rules = clauses = frozenset()
    native = frozenset(key for key, v in nodes.items() if (v in active) == bool(key[0]))
    return Local(price, rules, clauses, n, len(arcs), native, option in active)
