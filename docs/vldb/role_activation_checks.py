"""Price the registration channel from counter differences on synthetic histories."""

from collections import Counter
import json
from .role_activation import Lazy, Paced, ENTRIES, length
from .role_costs import require
from .role_setup_checks import Audit


def price(f):
    setup = f["setup"] + f["setup_writes"]
    comparisons = f["charged"]
    units = comparisons + f["setup_writes"]
    reads = sum(f[key] for key in (
        "shift_reads", "sort_index_reads", "register_reads", "pending_reads",
        "sorted_index_reads", "scan_index_reads", "cold_index_reads"))
    return Counter(original_linear=f["original_linear"], original_ordered=f["original_finger"]+setup,
                   comparisons=comparisons, setup=setup, writes=f["setup_writes"],
                   reads=reads, primary=units, combined=units+reads)


def check_buffer(axis, cursor):
    require(cursor.cache.bit_length() <= 64, "excess register")
    if cursor.ordered:
        original = [owner for i, owner in enumerate(axis.order) if (cursor.seen >> i) & 1]
        if axis.dense:
            require(cursor.cache == sum(1 << j for j in original), "wrong encounter bits")
        else:
            prefix = cursor.cache >> 56
            require(prefix <= len(axis.keys), "outside axis")
            expected = list(j for j in range(prefix) if j not in original)
            entries = cursor.cache & ENTRIES
            actual = [entries >> (7*i) & 127 for i in range(length(entries))]
            require(actual == expected, "missing unseen owner in queue")


class Trace(Audit):
    def __init__(self, keys, race=Paced, cap=9):
        super().__init__(keys, cap, race=race)

    def send(self, root, x, leader=True):
        super().send(root, x, leader)
        fees = self.result()
        machine = self.model
        axis = machine.axis
        check_buffer(axis, machine.cursors[root])
        require(fees["burst"] <= len(axis.keys), "migration repeated an inverse ordinal")
        post = fees["linear"] - fees["before_conversion"]
        probes = fees["finger"]
        require(fees["scan_index_reads"] == post <= probes, "missing lookup")
        require(fees["sorted_index_reads"] == probes, "extra sorted probe read")
        if not machine.paced:
            return
        costs = price(fees)
        base = min(costs["original_linear"], costs["original_ordered"])
        early = fees["before_conversion"]-costs["setup"]
        z = fees["reserved"]
        require(0 <= early <= fees["issued"], "preparation comparison balance")
        require(fees["cold_index_reads"] <= early + z + 1, "unfunded cold lookup")
        require(fees["sort_index_reads"] + fees["shift_reads"] + fees["cold_index_reads"]
                <= costs["setup"] + early + z, "unpriced ordinal read")
        require(probes + post + z + machine.credit <=
                2*(self.first-fees["before_conversion"]), "post-activation balance")
        require(costs["primary"] <= 2*base and costs["combined"] <= 4*base,
                "price envelope")


def activate(a):
    """Small exterior misses on one disposable root. Reset the list at each trial."""
    a.open("old")
    while not a.model.axis.ready:
        a.send("old", 1)
        a.send("old", None)
    a.close("old")


def stress(race, m=128, live=127):
    p = m//2
    order = list(range(1000+p, 1000+m))+list(range(1000, 1000+p))
    a = Trace(order, race=race)
    for i in range(live):
        a.open(i)
        for x in order[:p]:
            a.send(i, x)
    activate(a)
    cut = a.result()
    for i in range(live):
        a.send(i, order[p-1]+1)
    final = a.result()
    return dict(cut=price(cut), remapped_at_cut=cut["register_reads"],
                after=price(final), headers=final["headers"],
                remapped_total=final["register_reads"], burst=final["burst"])


def first_unseen(race, m=128):
    order = [*range(1001, 999+m), 1000, 999+m]
    a = Trace(order, race=race)
    activate(a)
    a.open(0)
    before = a.result()
    for x in order[:-2]:
        a.send(0, x)
        a.send(0, None)
    f = a.result() - before
    return dict(prices=price(f), cold=f["cold_index_reads"], appends=f["appends"],
                lookups=f["cache_lookups"], checks=f["word_tests"], deletes=f["deletes"])


class Queue(Paced):
    """Force the eight-slot queue even when an encounter mask fits."""

    queue_above = 0


class Unfunded(Queue):
    """Control for the combined price only."""

    def reserve(self, ordered_hit):
        return 0


def comparison(race, pair, n=127):
    # Independent reference still checks the comparison bound in the negative control.
    keys = ((2, 6, 4) if pair else (6, 2, 4)) + tuple(range(8, 19, 2))
    a = Audit(keys, race=race)
    activate(a)
    initial = a.result()
    for i in range(n):
        a.open(i)
        if pair:
            a.send(i, 2)
        a.send(i, 6)
        a.close(i)
    f = a.result()
    return dict(all=price(f), repeated=price(f-initial), cold=f["cold_index_reads"])


if __name__ == "__main__":
    print(json.dumps(dict(lazy=stress(Lazy), paced=stress(Paced),
                          old_order=first_unseen(Lazy), paced_order=first_unseen(Paced),
                          sharp=comparison(Queue, False), protected=comparison(Queue, True),
                          unprotected=comparison(Unfunded, True)), indent=2, sort_keys=True))
