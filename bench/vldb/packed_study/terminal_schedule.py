"""Forecast fixed-grant and early-release terminal views over actual dyadic page labels."""
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

from check_vector import WIDTH
from dyadic_model import Aligned
from output_schedule import ENTRY
from pool_model import PAGES, SLOTS, Run, pages
from pos_stream import digest
from stream_certificate import require

POLICIES = ("baseline", "natural", "unguarded", "guarded", "early", "early-direct",
            "natural-direct")
PREPASS = {"unguarded", "guarded", "early", "early-direct"}


def natural(trace, i):
    return i+1 == len(trace.sizes) or trace.arrival[i+1] < trace.arrival[i]


def views(chain):
    return int(bool(chain))+sum(b != a+1 for a, b in pairwise(chain))


def batches(count):
    return (count+WIDTH-1)//WIDTH


@dataclass(frozen=True)
class Group:
    first: int
    last: int
    retired: int
    copied: bool
    body: tuple
    entries: tuple


def schedule(trace, *, ends=None, direct=False):
    store = Aligned("dyadic")
    pending = {}
    output = []
    pressure = oversized = peak = active = 0

    def retire(t, last, run, copied):
        count = run.directory//ENTRY + int(not copied)
        first = last+1-count
        require(0 <= first <= last and run.body == sum(trace.sizes[first:last+int(copied)])
                - run.directory, "incorrect pending extent")
        output.append(Group(first, last, t, copied, tuple(run.payload), tuple(run.entries)))
        if run.used():
            run.write(store)

    for t, i in enumerate(trace.order()):
        stop = natural(trace, i) if ends is None else i in ends
        while True:
            if stop and (direct or i not in pending):
                retire(t, i, pending.pop(i, Run()), False)
                break
            run = pending.get(i, Run())
            required = run.needed(trace.sizes[i])
            if required > PAGES:
                retire(t, i-1, pending.pop(i), True)
                oversized += 1
            elif required-run.used() > len(store.free) or len(pending) == SLOTS and i not in pending:
                victim = max(pending, key=lambda j: (pending[j].used(), trace.arrival[j]))
                retire(t, victim-1, pending.pop(victim), True)
                pressure += 1
            else:
                pending.pop(i, None)
                run.extend(store, trace.sizes[i])
                peak = max(peak, PAGES-len(store.free))
                if stop:
                    retire(t, i, run, True)
                else:
                    pending[i+1] = run
                    active = max(active, len(pending))
                break
    require(not pending and len(store.free) == PAGES and store.pages == store.granted,
            "stranded pages or intervals")
    if ends is not None:
        require(not pressure and not oversized and len(output) == len(ends)
                and all(g.last in ends for g in output), "marked partition changed")
    return output, dict(pressure=pressure, oversized=oversized, grants=store.granted,
                        peak=peak, active=active)


def delivery(chain, prior, copied, permit, guard):
    """Choose the ordinary view count or a separate final view for a single span."""
    require(len(chain) >= pages(prior), "missing prefix pages")
    if not copied:
        return views(chain)+1, True, False
    complete = views(chain)
    if not permit:
        return complete, False, False
    split = views(chain[:pages(prior)])+1
    if guard and batches(split) > batches(complete):
        return complete, False, True
    return split, True, False


def summarize(trace, mode, placement):
    groups, scheduled = placement
    marked = bytearray((len(trace.sizes)+7)//8)
    totals = Counter(calls=2)
    for g in groups:
        marked[g.last//8] |= 1 << (g.last % 8)
        known = natural(trace, g.last)
        permit = mode in {"unguarded", "guarded"} or mode == "natural" and known
        guard = mode in {"natural", "guarded"}
        early = g.retired != trace.arrival[g.last] and permit
        totals["earlier"] += int(early)
        totals["singles"] += int(g.first == g.last)
        entries = ENTRY*(g.last-g.first)
        payload = sum(trace.sizes[g.first:g.last])-entries
        for chain, before, suffix in ((g.body, payload, trace.sizes[g.last]-ENTRY),
                                      (g.entries, entries, ENTRY)):
            count, via, denied = delivery(chain, before, g.copied, permit, guard)
            totals["inserted"] += before+suffix*int(not via)
            totals["direct_bytes"] += suffix*int(via)
            totals["guarded_bytes"] += suffix*int(denied)
            totals["denied"] += int(denied)
            totals["views"] += count
            totals["longest"] = max(totals["longest"], count)
            totals["calls"] += batches(count)
    require(totals["inserted"]+totals["direct_bytes"] == sum(trace.sizes),
            "incomplete terminal accounting")
    return dict(totals, **scheduled, pairs=len(groups), ends=digest(marked),
                bitmap=len(marked) if mode in PREPASS else 0)


def compare(trace, verify=None):
    """Preserving the original grants lets several delivery policies share one schedule."""
    fixed = schedule(trace)
    ends = {g.last for g in fixed[0]}
    result = {}
    for mode in POLICIES:
        if mode in {"early", "early-direct"}:
            plan = schedule(trace, ends=ends, direct=mode == "early-direct")
        elif mode == "natural-direct":
            plan = schedule(trace, direct=True)
        else:
            plan = fixed
        row = result[mode] = summarize(trace, mode, plan)
        if verify:
            verify(trace, plan[0], mode, row)
        original = result["baseline"]
        if mode != "natural-direct":
            require(row["ends"] == original["ends"] and row["pairs"] == original["pairs"],
                    "unexpected change to output intervals")
        if mode in {"natural", "guarded"}:
            require(row["calls"] <= original["calls"] and row["inserted"] <= original["inserted"]
                    and row["grants"] == original["grants"], "nominal request guard failed")
    return result
