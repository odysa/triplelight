"""Tiny online sign-closure scheduler. No complete streams or truth tables are inputs."""
from bisect import bisect_right

from ..oracle.cut import Certificate, minimum
from ..oracle.graph import LimitExceeded
from .signs import MODELS, Prefix, _rule, evaluate
from .sink import Counters
from .sink_price import Ledger
from .spokes import Seed


def _members(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length()-1
        mask ^= bit


def _region(rules, live, mode):
    """Keep obligations through solved vertices only where proof transfer needs them."""
    if mode in ("one_way", "combined"):
        # An unseen *incoming* negative can start at any other vertex.
        return (1 << len(rules))-1
    keep = live if mode in ("chronology", "simultaneous") else (1 << len(rules))-1

    def reachable(start):
        pending = 1 << start
        reached = 0
        while pending:
            bit = pending & -pending
            reached |= bit
            pending = (pending | rules[bit.bit_length()-1][1]) & keep & ~reached
        return reached

    return min((reachable(i) for i in _members(live)), key=int.bit_count)


def _growing(seed, width):
    return not seed.done and seed.pending[0] == seed.root and len(seed.first) < width


class _Boundary:
    """Query actual demanded pairs beyond an exposed seed, without a grid."""
    def __init__(self, rows, boundary):
        self.by_x, self.by_y = {}, {}
        for i in _members(boundary):
            x, y = rows[i]
            if x != y:
                self.by_x[x] = max(y, self.by_x.get(x, -1))
                self.by_y[y] = max(x, self.by_y.get(y, -1))
        self.x = sorted(self.by_x)
        self.suffix = [-1]*(len(self.x)+1)
        for i in reversed(range(len(self.x))):
            self.suffix[i] = max(self.suffix[i+1], self.by_x[self.x[i]])

    def requirements(self, f, r, width):
        x = f.first[-1] if f.first else -1
        y = r.first[-1] if r.first else -1
        left, right = _growing(f, width), _growing(r, width)
        # An already visible contact to the boundary is impossible. A
        # seed equal to an apparent new endpoint would be visible too.
        need_f = left and any(self.by_y.get(t, -1) > x for t in (r.root, *r.first))
        need_r = right and any(self.by_x.get(s, -1) > y for s in (f.root, *f.first))
        joint = (left and right and not (need_f or need_r)
                 and self.suffix[bisect_right(self.x, x)] > y)
        return need_f, need_r, joint


def _frozen(rows, rules, no, cursors, width):
    """Negative regions with immutable windows and no way back to a live row."""
    fixed = sum(1 << i for i in _members(no)
                if not any(_growing(cursors[key], width) for key in zip("fr", rows[i])))
    while True:
        leaking = sum(1 << i for i in _members(fixed) if rules[i][1] & ~fixed)
        if not leaking:
            return fixed
        fixed &= ~leaking


def _expose(rows, rules, region, live, yes, cursors, width, cover):
    active = {key for i in _members(region & live) for key in zip("fr", rows[i])}
    principals = len(active)
    constraints = selected = 0
    retired = region & ~(live | yes)
    if retired:
        index = None
        if cover:
            no = ((1 << len(rows))-1) & ~(live | yes)
            fixed = _frozen(rows, rules, no, cursors, width)
            index = _Boundary(rows, live | (no & ~(fixed | retired)))
        joint = []
        for i in _members(retired):
            s, t = rows[i]
            f, r = cursors["f", s], cursors["r", t]
            if index is None:
                a, b, both = _growing(f, width), _growing(r, width), False
            else:
                a, b, both = index.requirements(f, r, width)
            if a:
                active.add(("f", s))
            if b:
                active.add(("r", t))
            if both:
                joint.append((s, t))
        edges = {(s, t): Certificate.witnesses(1, 1) for s, t in joint
                 if ("f", s) not in active and ("r", t) not in active}
        if edges:
            cut = minimum(edges)
            constraints, selected = len(edges), cut.cost
            active.update(("f", s) for s, n in cut.forward.items() if n)
            active.update(("r", t) for t, n in cut.reverse.items() if n)
    return {k: cursors[k] for k in sorted(active)}, len(active)-principals, constraints, selected


def solve(graph, requests, plus, inverse, width, mode, alpha, beta, *, cover=True, audit=None, limit=8192):
    """Recompute the strongest available signs before each all-orientation bid."""
    rows = list(dict.fromkeys(requests))
    if (len(rows) > 16 or mode not in MODELS or type(width) is not int or not 1 <= width <= 16
            or type(limit) is not int or limit < 0):
        raise ValueError("expected a bounded sign instance")
    index = {pair: 1 << i for i, pair in enumerate(rows)}
    free = {p: graph.free(*p, plus) for p in rows}
    cursors = {(role, root): Seed(root, adj)
               for role, adj, roots in zip("fr", graph.orient(inverse), zip(*rows))
               for root in dict.fromkeys(roots)}
    stats = Counters()
    ledger = Ledger(alpha, beta)
    extra = constraints = selected_slots = 0
    while True:
        # Only delivered positions are visible. The reference evaluator
        # uses a paid-cell bitset for exhaustive checks, unused here.
        states = {key: Prefix(0, seed.arrived, seed.first, seed.complete, seed.done)
                  for key, seed in cursors.items()}
        rules = tuple(_rule(s, t, states["f", s], states["r", t], free[s, t], index) for s, t in rows)
        yes, no = evaluate(rules)
        live = sum(index.values()) & ~(yes | no[MODELS.index(mode)])
        if not live:
            break
        region = _region(rules, live, mode)
        roots, additional, edges, slots = _expose(rows, rules, region, live, yes, cursors, width, cover)
        extra += additional
        constraints += edges
        selected_slots += slots
        if audit is not None:
            audit({key: seed.length for key, seed in roots.items()})
        selected = ledger.fund(roots)
        if not selected:
            raise ArithmeticError("empty obligation or stalled funding")
        if stats.events+len(selected) > limit:
            raise LimitExceeded("sign_events")
        stats.rounds += 1
        stats.max_roots = max(stats.max_roots, len(roots))
        stats.events += len(selected)
        for key in selected:
            neighbor, _ = cursors[key].advance(width)
            stats.edges += neighbor is not None
    counts = ledger.finish(stats)
    del counts["cycles"]  # The chosen region can contain several components.
    counts.update(additional_offers=extra, joint_constraints=constraints, joint_slots=selected_slots)
    answers = {pair: bool(bit & yes) for pair, bit in index.items()}
    return counts, {key: seed.length for key, seed in cursors.items()}, answers
