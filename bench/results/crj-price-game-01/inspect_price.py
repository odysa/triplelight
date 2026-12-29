"""Private monotone prefix inspector for exact price distributions."""

import hashlib
import json

from bench.vldb.crj.oracle.graph import Cursor, pairs
from bench.vldb.crj.oracle.replay import verdict
from bench.vldb.crj.postings.check import Transcript
from bench.vldb.crj.postings.model import Prices, run
from bench.vldb.crj.postings.refine import Profile, witness
from capflow import Network
from game import check


def commitment(lengths):
    ordered = sorted((role, root, n) for (role, root), n in lengths.items())
    return hashlib.sha256(json.dumps(ordered, separators=(",", ":")).encode()).hexdigest()


class Inspector:
    """Use the same inspected portion of each BFS for every price query."""

    def __init__(self, graph, obj, old, backend, *, budget=4_000_000, max_probes=500_000_000):
        self.backend = backend
        self.budget, self.max_probes = budget, max_probes
        self.initial = self.extra = self.probes = 0
        self.network = None
        self.work = []
        self.edges = dict(zip("fr", graph.orient(obj["inverse"]), strict=True))
        self.meeting = obj["strategy"] == "meeting"
        batch = pairs(obj["pairs"])
        check(len(set(batch)) == len(batch) == old["pairs"], "duplicate pivot")
        seen = run(
            graph,
            batch,
            obj["plus"],
            obj["inverse"],
            meeting=self.meeting,
            advance=False,
            audit=Transcript(obj, graph),
        )
        for name in ("edges", "events", "rounds"):
            check(getattr(seen, name) == old[name], "different source trace")
        self.truth = {p: value for p, value in seen.answers.items() if graph.free(*p, obj["plus"]) is None}
        self.profiles = {}
        for (role, root), n in seen.lengths.items():
            p = Profile(role, root, self.edges[role], Prices(), set())
            check(p.extend(n) == n, "seed length past exhaustion")
            self.initial += n
            self.profiles[role, root] = p

    def materialize(self):
        if self.network is None:
            demands = {}
            for s, t in self.truth:
                f, r = self.profiles["f", s], self.profiles["r", t]
                if self.meeting:
                    self.probes += min(len(f.arrivals), len(r.arrivals))
                    if self.probes > self.max_probes:
                        raise RuntimeError("witness probes exceeded")
                demands[s, t] = witness(f, r, s, t, self.meeting)
            self.network = Network({root: p.keys for root, p in self.profiles.items()}, demands)
        return self.network

    def verify(self, plan):
        # Independent of the cut and its staircases. Reconstruct the FIFO
        # prefixes, then verify each Boolean result against the transcript.
        states = {}
        for (role, root), n in plan.items():
            state = Cursor(root, self.edges[role])
            for _ in range(n):
                state.step()
            states[role, root] = state
        for (s, t), truth in self.truth.items():
            f, r = states["f", s], states["r", t]
            met = self.meeting and not f.arrived.isdisjoint(r.arrived)
            claim = verdict(f, r, met)
            check(claim and claim[1] is truth, "bad prefix witness")

    def __call__(self, prices):
        record = dict(weights=prices, steps=[])
        self.work.append(record)
        previous = 0
        for _ in range(96):
            plan, curve, step = self.materialize().optimize(prices, self.backend)
            check(step["lower"] >= previous, "inspection decreased a lower bound")
            previous = step["lower"]
            pending = [
                self.profiles[root] for root, n in plan.items() if n > self.profiles[root].cursor.length
            ]
            step.update(pending=len(pending), extra=self.extra)
            record["steps"].append(step)
            if not pending:
                self.verify(plan)
                seal = commitment(plan)
                record.update(curve=curve, plan=seal)
                return curve
            self.network = None
            # Truncation offers exactly one optimistic position per unfinished
            # stream. Extend those positions geometrically and solve again.
            for p in pending:
                n = p.cursor.length
                stop = n + min(max(1, n), self.budget - self.extra)
                if stop <= n:
                    raise RuntimeError("inspection budget")
                self.extra += p.extend(stop)
                check(p.cursor.length > n, "stalled refinement")
        raise RuntimeError("refinement limit")
