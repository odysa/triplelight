"""Recompute every probe, encounter scan and clock directly from a synthetic history."""

from collections import Counter
from dataclasses import dataclass, field
import json

from . import role_finger as finger, role_lineup as lineup
from .role_costs import require
from .role_setup_race import Race


@dataclass
class Prefix:
    prior: set = field(default_factory=set)
    recent: set = field(default_factory=set)
    last: int | None = None
    last_minimum: int | None = None

    def candidates(self, order):
        return sum(1 << i for i, x in enumerate(order)
                   if x not in self.prior and x not in self.recent
                   and (self.last_minimum is None or self.last_minimum < x))

    def record(self, order, keys, x, leader):
        if x is None:
            self.prior.update(self.recent)
            self.recent.clear()
            self.last = self.last_minimum = None
            return 0, 0
        require(self.last is None or x > self.last, "unordered test input")
        self.last = x
        if not leader:
            require(x not in keys, "an alias cannot be a minimum")
            return 0, 0
        unseen = [k for k in keys if k not in self.prior and k not in self.recent]
        result, _, probes = finger.probe(order, self.candidates(order), x)
        require((result is not None) == (x in unseen), "explicit mask failed")
        self.last_minimum = x
        if x in unseen:
            self.recent.add(x)
            return 1+unseen.index(x), len(probes)
        return len(unseen), len(probes)

    def check(self, machine, order, actual):
        ranked = machine.sorted_state(actual)
        keys = order if ranked else machine.axis.keys
        seen = {x for i, x in enumerate(keys) if actual.seen >> i & 1}
        prior = {x for i, x in enumerate(keys) if actual.seen & ~actual.flags & (1 << i)}
        require(actual.last == self.last and seen == self.prior | self.recent and prior == self.prior,
                "direct verdict at intermediate cut")
        available = {x for i, x in enumerate(keys) if not (actual.seen | actual.flags) >> i & 1}
        mask = self.candidates(order)
        wanted = {x for i, x in enumerate(order) if mask >> i & 1}
        if not ranked and self.recent:
            high = max(self.recent)
            available = {x for x in available if x > high}
        require(available == wanted, "candidate set after simulated migration")


class Audit:
    def __init__(self, keys, cap=9, sliced=False, *, race=Race):
        self.model = race(keys, cap, sliced)
        self.log = {}
        self.order = sorted(keys)
        self.full = lineup.prices([self.order.index(x) for x in keys])
        self.first = self.second = self.count = 0

    def open(self, root):
        self.log[root] = Prefix()
        self.model.open(root)

    def close(self, root):
        del self.log[root]
        self.model.close(root)

    def send(self, root, x, leader=True):
        ready = self.model.axis.ready
        scan, path = self.log[root].record(self.order, self.model.axis.keys, x, leader)
        self.count += 1
        self.first += scan
        self.second += path
        self.model.emit(root, x, leader)
        f = self.model.fees
        paid = f["finger"] + f["linear"] + f["setup"]
        h = f["setup"] + f["paced_writes"]
        require(paid + f["paced_writes"] + self.model.credit <= 2*self.first and
                paid + f["paced_writes"] <= 2*(self.second + h), "prefix bounds")
        require(f["register_reads"]+f["pending_reads"] <= f["before_conversion"],
                "unfunded inverse mapping")
        require(f["setup"] <= self.full["comparisons"] and f["setup_writes"] <= self.full["moves"],
                "extra comparison or movement")
        require(f["discarded_probes"] <= f["finger"] and
                f["linear"] <= self.first and f["finger"] <= self.second, "probe charge")
        if self.model.axis.ready and not ready:
            require(f["setup"] == self.full["comparisons"] and f["setup_writes"] == self.full["moves"],
                    "partial setup")
            require([self.model.axis.keys[j] for j in self.model.axis.order] == self.order,
                    "different permutation")
            for handle, expected in self.log.items():
                expected.check(self.model, self.order, self.model.cursors[handle])
        else:
            self.log[root].check(self.model, self.order, self.model.cursors[root])

    def result(self):
        fees = self.model.fees
        info = Counter(fees)
        info.update(original_linear=self.first, original_finger=self.second, calls=self.count,
                    original_setup=self.full["comparisons"], original_moves=self.full["moves"],
                    charged=fees["setup"]+fees["linear"]+fees["finger"])
        return info


def finish_during_miss():
    replay = Audit((2, 4, 6, 8))
    replay.open(0)
    for x in (2, 4, 6, None, 9):
        replay.send(0, x)
    replay.open(1)
    replay.send(1, 10)
    require(not replay.model.cursors[1].seen and replay.model.cursors[1].flags == 15,
            "the scan winner must advance the ordered position")
    return replay.result()


def burst(live, m=128):
    p = m//2
    keys = list(range(1000, 1000+m))
    order = keys[p:]+keys[:p]
    replay = Audit(order)
    for i in range(live):
        replay.open(i)
        for x in order[:p]:
            replay.send(i, x)
    require(not replay.model.axis.ready, "early activation")
    replay.open(live)
    for x in range(1000):
        replay.send(live, x)
        if replay.model.axis.ready:
            break
    require(replay.model.axis.ready and replay.model.fees["register_reads"] == live*p,
            "large cut not attained")
    return replay.result()


def repeated_prefix(m=128, sliced=False):
    """Both sorted extrema survive while each first unseen interior hit restarts the backup scan."""
    order = [*range(1001, 999+m), 1000, 999+m]
    replay = Audit(order, sliced=sliced)
    replay.open(0)
    for x in range(1000):
        replay.send(0, x)
        if replay.model.axis.ready:
            break
    replay.close(0)
    replay.open(1)
    before = replay.result()
    for x in order[:-2]:
        replay.send(1, x)
        replay.send(1, None)
    return replay.result() - before


if __name__ == "__main__":
    print(json.dumps(dict(interrupted=finish_during_miss(), burst=burst(128),
                          post=repeated_prefix(), sliced=repeated_prefix(sliced=True)),
                     indent=2, sort_keys=True))
