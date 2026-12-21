"""Untimed finite checks for support-based witness-slot admissions."""
import argparse
from collections import Counter
from functools import lru_cache
from itertools import combinations, product
import json
from random import Random

from .contact_traces import _certificate, _first, _prepare
from .probe_traces import _Replay
from .rank_dispatch import replay
from .rank_shapes import hubs, surplus
from .ranked import evaluate
from .slots import POLICIES, Remap, Slots, safe_to_fill


def shape(name, n, k=33):
    if name == "mixed":
        return surplus(n, k, front=True, mixed=True)
    if name in ("front", "surplus"):
        return surplus(n, k, front=name == "front")
    return hubs(n, k, name="interleaved" if name == "striped" else name)


class Grid:
    def __init__(self, inputs, inverse=False):
        (self.graph, left, right), self.optimum = inputs
        if inverse:
            left, right = right, left
        self.rows, self.columns = [s for s, _ in left], [t for t, _ in right]
        self.n = len(self.rows)
        self.inverse = inverse
        self.closure = self.graph.closure(self.rows, True, inverse)
        self.events, self.visits = [], []
        self.reference = evaluate(self.graph, left, right, guard="dense", inverse=inverse,
                                  trace=self.events, decisions=self.visits)
        if self.reference.count != self.n**2 or not self.optimum <= len(self.events) <= 2 * self.optimum:
            raise ArithmeticError("wrong positive grid or retained price")

    def measure(self, policy, *, width=31, deny=False, election=None, renewal=None):
        job = _Replay(self.graph, self.inverse, False)
        rows, columns = self.rows, self.columns
        pair = lambda s, t: (s, t)
        prefix = _prepare(job, rows, columns, pair, True)
        complete, counters = _certificate(job, rows, columns, pair, True)
        if complete:
            raise ArithmeticError("expected rank work")
        prefix.update({k: counters[k] for k in ("included", "direct", "meet", "single", "skipped")})
        prefix.update(matched=self.n, probes=0, reserved=0, redeemed=0, transposed=False,
                      live_columns=self.n, events=len(job.events), edges=len(job.events),
                      groups=len(set(_first(job, job.anchor).values())), policy=policy,
                      index_declined=False, jump_limited=False)
        pairs, decisions, fields = replay(job, rows, columns, self.closure, policy,
                                           slot_width=width, slot_deny=deny, election=election,
                                           renewal=renewal)
        actual = [(s, t, yes) for _, s, t, _, yes in decisions]
        trace = [("fr".index(role), root, v, end) for _, _, _, role, root, _, v, end in job.events]
        if self.events != trace or self.visits != actual:
            raise ArithmeticError("owner packing changed retained work")
        prefix["bulk"] = self.n**2 - len(pairs)
        expected = dict(v=1, strategy="meeting", eligible=True, fallback=False, contact="meeting",
                        rows=self.n**2, pairs=len(pairs), sources=self.n, targets=self.n, plus=True,
                        inverse=self.inverse, predicate_known=True, events=len(trace), seeks=len(trace),
                        edges=self.reference.edges, rounds=job.rounds)
        expected.update({"contact_" + k: v for k, v in prefix.items()})
        expected.update(fields)
        return expected


def _supports(n, maximum, prefix=()):
    yield prefix
    for i in range(1, min(n, maximum) + 1):
        yield from _supports(n - i, i, prefix + (i,))


@lru_cache(maxsize=None)
def _worst(ordered, remaining, threshold):
    """Enumerate action trees independent of the sorted-deficit rule."""
    if not remaining:
        return sum(x > threshold for x in ordered)
    # The adversary can stop, increase an existing count or introduce a
    # new owner. All permutations of a support vector have equal value.
    high = _worst(ordered, remaining - 1, threshold)
    for i in range(len(ordered) + 1):
        next_state = list(ordered) + [0]
        next_state[i] += 1
        after = tuple(sorted((x for x in next_state if x), reverse=True))
        high = max(high, _worst(after, remaining - 1, threshold))
    return high


def admission(maximum=12):
    stats = Counter()
    for n in range(2, maximum + 1):
        for width in range(1, min(n, 6)):
            threshold = n // (width + 1)
            for ordered in _supports(n, threshold):
                if not ordered:
                    continue
                for available in range(1, width + 1):
                    # Previously admitted owners each consume at least one position.
                    left = n - sum(ordered) - (width - available)
                    for remaining in range(left + 1):
                        if _worst(ordered, remaining, threshold) > available:
                            stats["unsafe_history"] += 1
                            continue
                        states = ordered
                        got = 0
                        while safe_to_fill(states, available - got, remaining, threshold):
                            states = states[1:]
                            got += 1
                        expected = 0
                        for size in range(1, min(available, len(ordered)) + 1):
                            for subset in combinations(range(len(ordered)), size):
                                stats["subsets"] += 1
                                rest = tuple(x for i, x in enumerate(ordered) if i not in subset)
                                if _worst(rest, remaining, threshold) <= available - size:
                                    expected = size
                        if got != expected or got < min(len(ordered), max(0, available - remaining)):
                            raise ArithmeticError("unjustified or suboptimal grant")
                        stats.update(valid=1, grants=got, stricter=int(got > max(0, available - remaining)))
    stats["oracle_states"] = _worst.cache_info().currsize
    _worst.cache_clear()
    return dict(stats)


def regret():
    """Early safe grants can still lose to a more conservative history."""
    results = {}
    for policy in ("reset", "fill", "deficit"):
        slots = Slots(6, policy, width=1)
        grants = []
        for batch in ((1, 1, 2, 3), (2,), (2,)):
            for rank in batch:
                slots.consume(rank)
            grants.append(slots.resolve())
        missed = {r: slots.total[r] for r in slots.total if r not in slots.bits}
        results[policy] = dict(grants=grants, missed=max(missed.values()))
    return results


def shuffled(seed=1024, samples=32):
    """Verify every folded suffix result at one boundary per mutable state."""
    rng = Random(seed)
    stats = Counter()
    for width, n, policy, deny, _ in product(range(1, 5), (6, 11, 19), POLICIES,
                                             (False, True), range(samples)):
        keys = list(range(rng.randrange(1, 5)))
        mask = Remap(n, policy, width=width, deny=deny, labels=keys)
        ranks = [0] * n
        facts = [set() for _ in ranks]
        order = list(range(n))
        rng.shuffle(order)
        top = 0

        def mark(j, f):
            facts[j].add(f)
            mask.mark(j, f)

        for pos, j in enumerate(order):
            if pos > width and rng.randrange(4) == 0:
                rank = None
            elif pos <= width or rng.randrange(3) == 0:
                top += 1
                rank = top
            else:
                rank = rng.randint(1, top)
            for _ in range(3):
                mark(rng.randrange(n), rng.choice(keys))
            mask.change(j, rank)
            ranks[j] = rank
            if rank is not None:
                mask.flush(rank)
            if pos and rng.randrange(3) == 0:
                previous = rng.choice(order[:pos])
                if ranks[previous] is not None:
                    mask.change(previous, None)
                    ranks[previous] = None
            if pos == width:
                stats["denied" if deny else "resets"] += 1
            start = rng.randrange(n + 1)
            for f in keys:
                present = {r for r in range(1, top + 1) if mask.code(r) and rng.randrange(2)}
                raw = next((i for i in range(start, n) if ranks[i] is not None
                            and ranks[i] not in present and f not in facts[i]), n)
                if mask.successor(start, f, present) != raw:
                    raise ArithmeticError("an admission changed the exact successor")
                stats["suffixes"] += 1
            mask.validate()
            stats["mutations"] += 1
        stats["discarded"] += mask.slots()["slot_discarded"]
        stats["sequences"] += 1
    return dict(stats)


def states():
    return dict(admissions=admission(), regret=regret(), folds=shuffled())


def grid():
    results = []
    names = ("skew", "split", "striped", "front", "surplus", "mixed")
    for name, inverse in product(names, (False, True)):
        n = 128
        fixture = Grid(shape(name, n), inverse)
        for policy in ("fold", *POLICIES):
            raw = fixture.measure(policy)
            results.append(dict(name=name, inverse=inverse, n=n, policy=policy, price=fixture.optimum,
                                events=raw["events"], visits=raw["pairs"],
                                checks=raw["contact_ordinal_checks"], jumps=raw["rank_jumps"],
                                masks=raw["mask_nodes"], discarded=raw.get("slot_discarded", 0),
                                packed=raw.get("slot_used"), early=raw.get("slot_slack"),
                                passive=raw.get("slot_passive")))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("section", choices=("states", "grid"))
    section = parser.parse_args().section
    print(json.dumps(grid() if section == "grid" else states(), sort_keys=True))
