"""Run the registered recent-use gates, charging their state to the source owner on every request."""
import argparse
from pathlib import Path

from audit_pack import require
from causal import Controller, Demand, MAX, Step
from causal_replay import FILE, SHA256, read, replay
from causal_study import POLICIES
from paired_geometry import capture, sparse
from paired_scope import pinned
from placement_study import instances
from prepare import digest
from source_cache import emit
from source_screen import groups, signature


PROTOCOL = "81a63ada1bd4046336104d75bdd4f64ab88a7d53"
WINDOWS = (1, 4, 16, 64)
GATES = (0, 1, 2)


class Ring:
    """One logical stream of posting starts within an immutable directory."""
    __slots__ = ("data", "next")

    def __init__(self, size):
        require(size > 0, "empty history")
        self.data = [MAX]*size
        self.next = 0

    @property
    def charge(self):
        return 8*(len(self.data)+1)

    def observe(self, origin):
        require(0 <= origin < MAX, "invalid posting start")
        prior = self.data.count(origin)
        self.data[self.next] = origin
        self.next = (self.next+1) % len(self.data)
        return prior


class Funded(Demand):
    """An offer may be suppressed, but an already occupied slot remains usable."""
    __slots__ = ("debit", "enabled")

    def __init__(self, axis, request, debit, enabled):
        self.debit = debit
        self.enabled = enabled
        super().__init__(axis, request)

    def floor(self, grant):
        return super().floor(grant+self.debit)

    def price(self, grant, clip=None):
        return super().price(grant+self.debit, clip)

    def offer(self, capacity, budget, policy):
        if not self.enabled:
            return 0, 0, None, 0, 0
        return super().offer(capacity, budget, policy)


def collect(axis, events, size, catalogue):
    # The same immutable sequence drives every controller. No per-arm
    # state, including previous outcomes, influences the ring contents.
    ring = Ring(size)
    paid = [p._replace(ceiling=p.ceiling-ring.charge) for p in POLICIES]
    histories = [[(Controller(p), []) for p in paid] for _ in GATES]
    counts, empty = [], []
    for event in events:
        seen = ring.observe(event.plan.origin)
        counts.append(seen)
        for gate, row in zip(GATES, histories, strict=True):
            current = Funded(axis, event, ring.charge, seen >= gate)
            if gate == 0:
                empty.append([current.lower, current.upper])
            for control, trace in row:
                trace.append(control.step(current))

    table = []
    for row in histories:
        labels = []
        for _, trace in row:
            token = signature(trace)
            catalogue[token] = trace
            labels.append(token)
        table.append(labels)
    return dict(debit=ring.charge, comparisons=len(events)*size, seen=counts, empty=empty, traces=table)


def anonymous(axis, requests):
    """Evaluator only. A zero distance identifies a first visit."""
    rows, last = [], {}
    for t, req in enumerate(requests):
        key = req.plan.origin
        first, stop = req.core
        rows.append((t-last.get(key,t), axis[stop]-axis[first]))
        last[key] = t
    return rows


def distinct(pool, table, requests):
    """Recover original query boundaries without releasing membership or terms."""
    selected = []
    for i, item in enumerate(pool):
        for _, group in groups([item]):
            spans = [table.get(k) for k in group]
            if not all(spans):
                continue
            spans.sort(key=lambda s: s.hi-s.lo)
            if spans[0].hi-spans[0].lo < 512:
                continue
            if spans[-1].hi-spans[-1].lo > 16*(spans[0].hi-spans[0].lo):
                require(requests[len(selected)].plan.origin == spans[0].lo, "query order discrepancy")
                selected.append(i)
    require(len(set(selected)) == len(selected) == len(requests), "repeated or missing query")
    return len(selected)


def study(pool, axis, table, proof, terms, traces):
    require(digest(FILE.read_bytes()) == SHA256, "wrong causal control")
    reference = replay(read(FILE))
    orders = instances(pool, axis, table, proof, terms, traces)
    require(set(orders) == set(reference), "wrong case set")
    count = distinct(pool, table, orders["corpus"])
    catalogue, results = {}, {}
    for name, reqs in orders.items():
        events = anonymous(axis, reqs)
        panels = [collect(axis, reqs, h, catalogue) for h in WINDOWS]
        results[name] = dict(events=events, panels=panels)
    return dict(protocol=PROTOCOL, source=SHA256, choices=POLICIES, fields=Step._fields,
                windows=WINDOWS, gates=GATES, distinct=count, results=results, catalogue=catalogue)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    axes, tables, proof = capture(corpus, args.store)
    dictionary, data = sparse(args.store, tables, proof, 0)
    emit(study(corpus, axes[0], tables[0], proof, dictionary, data[0][0]), args.archive)
