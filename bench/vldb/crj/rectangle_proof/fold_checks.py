"""Changing rank/class proofs, suffix failure and sparse-column stress."""
from collections import deque
from copy import deepcopy
from itertools import product
import argparse
import json
from random import Random

from .fold import Masks, PLANS
from .rank_checks import _cost
from .rank_dispatch import MASKED, scan
from .rank_shapes import complement
from .ranked import evaluate


def _check(index, state, marks, label, start, reached):
    # The packed tree only hides ranks 1 through 31. A returned high rank
    # is checked separately, even if it is in the current row's reached set.
    want = next((j for j in range(start, len(state))
                 if j not in marks and state[j] is not None
                 and not (1 <= state[j] <= 31 and state[j] in reached)), len(state))
    got = index.successor(start, label, reached)
    if got != want:
        raise ArithmeticError((state, marks, label, start, reached, want, got))
    index.validate()


def exhaustive(n, policy):
    """Explore the full one-label transition graph, quotienting away counters."""
    # n <= 3 cannot trigger compaction. The effective state consists of
    # immutable owners, local facts and the proof bits at internal nodes.
    def key(state, marks, index):
        return state, marks, tuple(sorted((k, h) for k, h in index._rules.items() if h))

    root = (0,) * n, frozenset(), Masks(n, policy)
    seen = {key(*root)}
    work = deque([root])
    queries = updates = 0
    while work:
        state, marks, index = work.popleft()

        def enqueue(state, marks, trial):
            code = key(state, marks, trial)
            if code not in seen:
                seen.add(code)
                work.append((state, marks, trial))

        for j, rank in enumerate(state):
            if rank is None:
                continue
            for new in ((None, 1, 31, 32) if rank == 0 else (None,)):
                trial = deepcopy(index)
                trial.change(j, new)
                trial.validate()
                updates += 1
                enqueue(state[:j] + (new,) + state[j + 1:], marks, trial)
            if j not in marks:
                trial = deepcopy(index)
                trial.mark(j, 0)
                trial.validate()
                updates += 1
                enqueue(state, marks | {j}, trial)
        for start, reached in product(range(n), ((), (1,), (31,), (1, 31, 32))):
            trial = deepcopy(index)
            _check(trial, state, marks, 0, start, reached)
            queries += 1
            enqueue(state, marks, trial)
    return dict(n=n, policy=policy, states=len(seen), queries=queries, updates=updates)


def random_replay(n, seed, limit):
    rng = Random(seed)
    ranks = [0] * n
    local = [set() for _ in range(7)]
    tables = {p: Masks(n, p, stop_after=limit) for p in PLANS}
    for step in range(4 * n + 1):
        label = rng.randrange(len(local))
        if n:
            column = rng.randrange(n)
            if step % 2 == 0 and ranks[column] is not None:
                rank = None if ranks[column] else rng.choice([1, 2, 3, 30, 31, 32, 33, 99])
                for index in tables.values():
                    index.change(column, rank)
                ranks[column] = rank
            for _ in range(1 + step % 5):
                j = rng.randrange(n)
                local[label].add(j)
                for index in tables.values():
                    index.mark(j, label)
        for start in (0, rng.randrange(n + 1)):
            reached = {r for r in ranks if r and rng.getrandbits(1)}
            for index in tables.values():
                _check(index, ranks, local[label], label, start, reached)
    results = {p: table.counters() for p, table in tables.items()}
    for key in ("queries", "nodes", "probes", "local", "reuses", "fills", "bits"):
        if results["cache"][key] != results["fold"][key]:
            raise ArithmeticError("lifting changed useful search work")
    return dict(n=n, seed=seed, stop_after=limit, plans=results)


def grid(n, period):
    (graph, left, right), opt = complement(n, period)
    cut = _cost(graph, left, right)
    visits, events = [], []
    run = evaluate(graph, left, right, decisions=visits, trace=events, guard="dense")
    if run.count != n * n or cut != opt or not opt <= run.events <= 2 * opt:
        raise ArithmeticError("grid disagrees with cut or price")
    strategies = {}
    for mode in ("bits", *MASKED):
        v, e, _, stats = scan(graph, [s for s, _ in left], [t for t, _ in right], False, mode)
        if (v, e) != (visits, events):
            raise ArithmeticError("lookup policy changed the schedule")
        if mode == "bits" and period == 2 and n % 2 == 0:
            p = n // 2
            if (len(e) != 10 * n - 4 or len(v) != 5 * p - 1
                    or stats["rank_jumps"] != (n - 1) * (p - 1)
                    or stats["rank_alternations"] != (n - 3) * (p - 2)):
                raise ArithmeticError("periodic price")
        if mode == "branch" and period == 0 and stats["mask_fills"]:
            raise ArithmeticError("branch should remain empty")
        fields = {"contact_ordinal_checks", "contact_local_hops", "rank_jumps", "rank_alternations"}
        # The grid publishes counts. In a single trial a pressure flag
        # contributes zero or one. The native trace keeps its Boolean type.
        strategies[mode] = {k: int(v) if type(v) is bool else v for k, v in stats.items()
                            if k.startswith("mask_") or k in fields}
    return dict(n=n, period=period, optimum=cut, events=run.events, explicit=run.explicit,
                histogram_lookups=run.lookups, strategies=strategies)


def suffix(n, period):
    """Standalone post-qualification trace. Deliberately excludes all earlier work."""
    if n < 4 or n & (n - 1):
        raise ValueError("expected power of two")
    plans = {}
    label, reached = 17, (1,)
    for plan in PLANS:
        memo = Masks(n, plan)
        for j in range(n):
            local = (j + 1) % period == 0 if period else j > 0 and j.bit_count() == 1
            if local:
                memo.mark(j, label)
            else:
                memo.change(j, 1)
        for _ in range(n):
            if memo.successor(0, label, ()) != 0 or memo.successor(1, label, reached) != n:
                raise ArithmeticError("wrong complement")
        memo.validate()
        stats = memo.counters()
        h = n.bit_length() - 1
        if period == 0 and plan == "branch":
            # The successful descent to zero takes h+1 nodes. The partial
            # suffix spine has h nodes and its h full siblings have 2i+1 each.
            if stats["nodes"] != n * (h + 1) ** 2:
                raise ArithmeticError("branch separation")
        plans[plan] = stats
    return dict(n=n, period=period, queries=2 * n, plans=plans)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=["states", "grid", "suffix"])
    part = parser.parse_args().part
    if part == "states":
        result = dict(exhaustive=[exhaustive(n, p) for n in (1, 2, 3) for p in PLANS],
                      changing=[random_replay(n, 673 + n, limit) for n in (0, 1, 3, 17, 64, 127)
                                for limit in (0, 5, None)])
    elif part == "grid":
        result = [grid(n, period) for n in (4, 16, 32, 128) for period in (0, 2, 8)]
    else:
        result = [suffix(n, period) for n in (128, 1024, 32768) for period in (0, 2, 64)]
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
