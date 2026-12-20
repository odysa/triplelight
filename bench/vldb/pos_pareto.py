#!/usr/bin/env python3
"""Compare explicit prices and exact global call caps on verified POS menus."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from dataclasses import dataclass
import gzip
from itertools import accumulate
from pathlib import Path

if __package__:
    from .pos_budget import Allocation, relaxed_twice
    from .verify_frames import check
else:
    from pos_budget import Allocation, relaxed_twice
    from verify_frames import check


RATES = (0, 250, 500, 1000, 2000, 6000)
PRICES = (0, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)
KINDS = ("inline", "whole", "prefix", "suffix", "slice", "merged")


@dataclass(frozen=True)
class Action:
    kind: str
    stored: int
    source: int
    calls: int

    def cost(self, rate, price=0):
        return 1000 * self.stored + rate * (self.stored + self.source + price * self.calls)


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as stream:
        yield from csv.DictReader(stream)


def load(path):
    samples = defaultdict(lambda: defaultdict(list))
    for row in records(path):
        group = row["suite"], row["codec"]
        actions = samples[group][int(row["block"])]
        kind, stored = row["kind"], int(row["stored"])
        plain = Action(kind, stored, int(row["source"]), int(row["calls"]))
        check(plain.calls in (0, 1, 2) and kind in KINDS[:-1], "invalid read count or kind")
        actions.append(plain)
        if plain.calls == 2:
            merged = Action("merged", stored, int(row["combined_source"]), int(row["combined_calls"]))
            check(kind == "slice" and merged.calls == 1 and merged.source >= plain.source,
                  "invalid merged read")
            actions.append(merged)
    for frames in samples.values():
        for menu in frames.values():
            order = [KINDS.index(o.kind) for o in menu]
            check(order == sorted(set(order)) and order[0] == 0 and menu[0].calls == 0,
                  "missing local frame or invalid tie order")
    check(samples, "missing options")
    return samples


def best(menu, rate, price=0):
    # Python min retains input order on a complete tie, as does the writer.
    return min(menu, key=lambda action: (action.cost(rate, price), action.source))


def audit(samples, histories):
    allowed = {"local": 1, "budget": 2, "balance": 4, "slice": 5}
    seen = set()
    for path in histories:
        for row in records(path):
            group = row["suite"], row["codec"]
            block, rate, policy = int(row["block"]), int(row["reads_per_k"]), row["policy"]
            key = group, block, policy, rate
            check(key not in seen and (rate == 0 if policy == "local" else rate in RATES),
                  "unexpected historical receipt")
            seen.add(key)
            legal = KINDS[:allowed[policy]]
            action = best((o for o in samples[group][block] if o.kind in legal), rate)
            check((action.kind, action.stored, action.source)
                  == (row["kind"], int(row["stored"]), int(row["source"])),
                  f"historical price mismatch at {key}")
    expected = sum(len(frames) for frames in samples.values()) * (1 + 3 * len(RATES))
    check(len(seen) == expected, "missing historical receipt")


def dynamic(menus, rate):
    """Independent quadratic check over original actions at every exact call count."""
    previous = [0]
    for menu in menus:
        current = [float("inf")] * (len(previous) + 2)
        for action in menu:
            cost = action.cost(rate)
            for k, value in enumerate(previous, action.calls):
                trial = value + cost
                if trial < current[k]:
                    current[k] = trial
        previous = current
    return list(accumulate(previous, min))


def allocations(menus, rate):
    # Take the least cost feasible with *at most* c donor reads. Padding a
    # frame with unused slots ensures nonnegative marginal benefits.
    levels = [[best([o for o in menu if o.calls <= c], rate) for c in range(3)] for menu in menus]
    costs = [[o.cost(rate) for o in level] for level in levels]
    initial = sum(v[0] for v in costs)
    gains = [(x - y, y - z) for x, y, z in costs]
    solution = Allocation(gains)
    envelope = relaxed_twice(gains)
    bound = max([0] + [b - a for a, b in gains])
    optimum = [initial - gain for gain in solution.values]
    check(optimum == dynamic(menus, rate), "budget disagrees with independent dynamic program")
    gaps = [u - 2 * v for u, v in zip(envelope, solution.values)]
    check(0 <= min(gaps) and max(gaps) <= bound, "invalid scalar relaxation gap")
    return solution, levels, optimum, gaps, bound


def totals(chosen):
    counts = Counter(o.kind for o in chosen)
    return [sum(o.stored for o in chosen), sum(o.stored + o.source for o in chosen),
            sum(o.calls for o in chosen), *(counts[k] for k in KINDS)]


def price_grid(menus, rate):
    separate = [[o for o in menu if o.kind != "merged"] for menu in menus]
    base = [best(menu, rate) for menu in separate]
    for price in PRICES:
        merge = [menu[-1] if price and o.calls == 2 and menu[-1].source - o.source <= price else o
                 for menu, o in zip(menus, base)]
        charged = [best(menu, rate, price) for menu in separate]
        joint = [best(menu, rate, price) for menu in menus]
        optimal = sum(o.cost(rate, price) for o in joint)
        for strategy, plan in (("fixed", base), ("merge", merge), ("price", charged), ("joint", joint)):
            cost = sum(o.cost(rate, price) for o in plan)
            check(cost >= optimal, "invalid joint price")
            yield [price, strategy, cost, *totals(plan)]


def table(stack, path, fields):
    writer = csv.writer(stack.enter_context(path.open("x")), lineterminator="\n")
    writer.writerow(["suite", "codec", "reads_per_k", *fields])
    return writer


def run(samples, root):
    with ExitStack() as stack:
        fields = ["stored", "requested", "calls", *KINDS]
        prices = table(stack, root / "prices.csv", ["price", "strategy", "cost", *fields])
        curve = table(stack, root / "caps.csv", ["cap", "cost", "twice_gap", "twice_bound", "pair_slots"])
        plans = table(stack, root / "plans.csv", ["cap", "cost", *fields])
        for group, frames in sorted(samples.items()):
            menus = list(frames.values())
            for rate in RATES:
                key = [*group, rate]
                solution, levels, optimum, gaps, bound = allocations(menus, rate)
                for row in price_grid(menus, rate):
                    price, strategy, cost, _, _, calls, *_ = row
                    if strategy == "joint":
                        check(cost == min(v + rate * price * k for k, v in enumerate(optimum)),
                              "scalar optimum disagrees with cap frontier")
                        check(gaps[calls] == 0, "a price winner has a positive duality gap")
                    prices.writerow([*key, *row])
                for k, cost in enumerate(optimum):
                    curve.writerow([*key, k, cost, gaps[k], bound, solution.splits[k]])
                    if k % max(1, len(menus) // 8) == 0 or k == len(optimum) - 1:
                        slots = solution.plan(k)
                        plan = [level[c] for level, c in zip(levels, slots)]
                        check(sum(o.calls for o in plan) <= k and sum(o.cost(rate) for o in plan) == cost,
                              "infeasible recovered plan")
                        plans.writerow([*key, k, cost, *totals(plan)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("options", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--history", type=Path, nargs="+")
    args = parser.parse_args()
    samples = load(args.options)
    if args.history:
        audit(samples, args.history)
    args.output.mkdir()
    run(samples, args.output)


if __name__ == "__main__":
    main()
