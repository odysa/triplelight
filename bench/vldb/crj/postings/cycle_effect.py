"""Untimed trajectory ablation at a single simultaneous negative group."""
from array import array
from collections import Counter

from .cycles import _Cycles
from .sink import run
from .sink_price import Ledger

COUNTERS = ("events", "ends", "fresh", "repeat")
VARIANTS = ("plain", "transfer", "descent", "both")


def _counts(seed):
    # Every first arrival apart from a seed return enqueues one
    # vertex. Every list end removes exactly one queue entry.
    fresh = len(seed.arrived)
    ends = fresh + 1 - int(seed.root in seed.arrived) - len(seed.pending)
    return seed.length, ends, fresh, seed.length-ends-fresh


class _Trace(_Cycles):
    """Only the private comparison sees role identities and posting keys."""
    def __init__(self, variant, codes):
        super().__init__("transfer" if variant == "plain" else variant, None)
        self.plain = variant == "plain"
        self.codes = codes
        self.timeline = array("I")
        self.seeds = {}
        self.postings = set()
        self.rounds = self.events = self.revisits = self.bypassed = 0
        self.opportunity = self.group = self.members = None
        self.tester = _Cycles("descent", None)

    def close(self, sink, demands, index, answers, sources, targets):
        args = sink, demands, index, answers, sources, targets
        if self.tester.close(*args):
            group = frozenset(key for i in sink for key in zip("fr", demands[i]))
            if self.opportunity is None:
                self.group = group
                self.members = frozenset(sink)
                self.opportunity = (self.rounds, self.events, len(sink))
            if (self.members != frozenset(sink) or group != self.group
                    or self.opportunity[0]+self.revisits != self.rounds):
                raise ArithmeticError("expected one consecutive opportunity")
            self.revisits += 1
        return not self.plain and super().close(*args)

    def record(self, anchor, roots, selected, stats):
        super().record(anchor, roots, selected, stats)
        if (self.opportunity and not self.descent_groups
                and self.opportunity[0]+self.revisits == stats.rounds):
            self.bypassed += len(selected)
        for key in selected:
            seed = self.seeds[key] = roots[key]
            # In an immutable ordered posting the predecessor and its
            # zero-based successor offset name the same logical cell.
            self.postings.add((key[0], seed.pending[0], seed.offset))
            self.timeline.append(self.codes[key])
        self.timeline.append(0)
        self.rounds, self.events = stats.rounds, stats.events

    def finish(self, stats, ledger):
        self.prefixes = {k: _counts(v) for k, v in self.seeds.items()}
        self.seeds.clear()
        if (sum(v[0] for v in self.prefixes.values()) != stats.events
                or sum(v[1] for v in self.prefixes.values()) != stats.events-stats.edges):
            raise ArithmeticError("cursor accounting disagreement")
        totals = dict(events=stats.events, edges=stats.edges, rounds=stats.rounds,
                      distinct=len(self.postings), transfer_no=self.transfer_no,
                      descent_groups=self.descent_groups, descent_no=self.descent_no)
        if ledger:
            bill = ledger.finish(stats)
            if len(self.postings) != bill["items"]:
                raise ArithmeticError("posting identities disagree")
            totals.update(items=bill["items"], paid=bill["paid"])
        return totals


def _change(before, after):
    result = {}
    for direction, small, large in (("lost", after, before), ("added", before, after)):
        postings = large.postings-small.postings
        by_side = {}
        for role in "fr":
            c = dict(roles=0, cells=sum(key[0] == role for key in postings), **dict.fromkeys(COUNTERS, 0))
            for key, new in large.prefixes.items():
                old = small.prefixes.get(key, (0, 0, 0, 0))
                if key[0] == role and new[0] > old[0]:
                    c["roles"] += 1
                    for label, a, b in zip(COUNTERS, old, new, strict=True):
                        c[label] += b-a
            by_side[role] = c
        result[direction] = by_side
    return result


def _rejoin(trace, lengths):
    need = {trace.codes[k]: n for k, n in lengths.items() if n}
    for i, x in enumerate(trace.timeline, 1):
        if x in need:
            need[x] -= 1
            if not need[x]:
                del need[x]
        if not need:
            return i
    raise ArithmeticError("never reached previously needed prefix")


def _toggle(before, after):
    if (before.members != after.members or before.group != after.group or before.opportunity != after.opportunity
            or before.descent_groups or after.descent_groups != 1):
        raise ArithmeticError("expected one matched early discharge")
    rounds, events, size = before.opportunity
    split = rounds+events
    first = before.timeline.index(0, split)+1
    if (before.timeline[:split] != after.timeline[:split]
            or before.timeline[split:first] == after.timeline[split:first]):
        raise ArithmeticError("unexpected first divergence")
    stop = split+before.revisits+before.bypassed
    ids = {before.codes[k] for k in before.group}
    counts = Counter(before.timeline[:stop])
    if not set(before.timeline[split:stop]) <= {0, *ids}:
        raise ArithmeticError("extra role at component opportunity")
    lengths = {k: counts[before.codes[k]] for k in before.group}
    if any(before.prefixes.get(k) != after.prefixes.get(k) for k in before.group):
        raise ArithmeticError("original component did not fully catch up")
    catch = _rejoin(after, lengths)
    return dict(common_rounds=rounds, common_events=events, members=size,
                sources=sum(k[0] == "f" for k in before.group),
                targets=sum(k[0] == "r" for k in before.group),
                bypassed_rounds=before.revisits, bypassed_events=before.bypassed,
                catch_up_events=catch-after.timeline[:catch].count(0)-events,
                delta=_change(before, after))


def experiment(graph, rows, plus, inverse, width, priced, expected):
    codes = {k: rank for rank, k in enumerate(dict.fromkeys(
        key for pair in rows for key in zip("fr", pair)), 1)}
    trials, totals = {}, {}
    for variant in VARIANTS:
        trace = trials[variant] = _Trace(variant, codes)
        ledger = Ledger(4, 1) if priced else None
        counts, answers = run(graph, rows, plus, inverse, width, cycle=trace,
                              finance=ledger.fund if ledger else None)
        if answers != expected:
            raise ArithmeticError("sign intervention changed an answer")
        totals[variant] = trace.finish(counts, ledger)
        del answers, ledger
    plain, transfer, descent, both = (trials[key] for key in VARIANTS)

    def changed(x, y):
        return {(k, x.prefixes.get(k), y.prefixes.get(k)) for k in codes
                if x.prefixes.get(k) != y.prefixes.get(k)}

    if (plain.members != transfer.members or changed(plain, descent) != changed(transfer, both)
            or plain.postings-descent.postings != transfer.postings-both.postings
            or descent.postings-plain.postings != both.postings-transfer.postings):
        raise ArithmeticError("transfer status changed the effect of exclusion")
    return dict(totals=totals, overall=_change(plain, both), transfer=_change(plain, transfer),
                with_transfer=_toggle(transfer, both), without_transfer=_toggle(plain, descent))
