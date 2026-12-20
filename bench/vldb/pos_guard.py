#!/usr/bin/env python3
"""Price extra endpoint choices with bounded stored bytes, read bytes and calls."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys

if __package__:
    from .pos_budget import Allocation
    from .pos_pareto import Action, RATES, dynamic, load, records
    from .verify_frames import check
else:
    from pos_budget import Allocation
    from pos_pareto import Action, RATES, dynamic, load, records
    from verify_frames import check


MAX_PRICE = 2**32 - 1
VARIANTS = ("last", "window", "both")


@dataclass(frozen=True)
class Totals:
    stored: int
    read: int
    calls: int

    def score(self, price):
        return 1000 * self.stored + price * self.read

    def fits(self, limit):
        return self.stored <= limit.stored and self.read <= limit.read and self.calls <= limit.calls


def total(actions):
    return Totals(sum(a.stored for a in actions), sum(a.stored + a.source for a in actions),
                  sum(a.calls for a in actions))


class Oracle:
    """Exact choice at an integer read price and a single call cap."""

    def __init__(self, menus, price):
        self.levels = []
        gains = []
        for menu in menus:
            winners = [None] * 3
            for item in menu:
                rank = item.cost(price), item.source
                for c in range(item.calls, 3):
                    if winners[c] is None or rank < winners[c][0]:
                        winners[c] = rank, item
            a, b, c = [rank[0] for rank, _ in winners]
            self.levels.append([action for _, action in winners])
            gains.append((a - b, b - c))
        self.solution = Allocation(gains)

    def plan(self, cap):
        return [level[k] for level, k in zip(self.levels, self.solution.plan(cap))]


def lower_bound(value, price, rate, baseline):
    """Lagrangian lower bound on the integer objective for any feasible plan."""
    if price >= rate:
        return value.score(price) - (price - rate) * baseline.read
    if not price:
        return value.score(0)
    numerator = rate * value.score(price) - 1000 * (rate - price) * baseline.stored
    return -(-numerator // price)


def guarded(rate, baseline, optimum):
    """Find the best feasible result exposed by this deterministic price oracle.

    Higher prices never increase read bytes and never decrease stored bytes.
    Use doubling above the target, where the distance to the boundary is unknown.
    """
    seen = {}

    def solve(price):
        if price not in seen:
            value = optimum(price, baseline.calls)
            check(value.calls <= baseline.calls, "infeasible price oracle")
            seen[price] = value
        return seen[price]

    chosen = rate
    target = solve(rate)
    if target.stored > baseline.stored:
        lo, hi = 0, rate
        check(solve(lo).stored <= baseline.stored, "baseline missing from expanded menu")
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if solve(mid).stored <= baseline.stored:
                lo = mid
            else:
                hi = mid
        chosen = lo
    elif target.read > baseline.read:
        lo = hi = rate
        step = 1
        while hi < MAX_PRICE and solve(hi).read > baseline.read:
            lo, hi = hi, min(MAX_PRICE, hi + step)
            step *= 2
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if solve(mid).read > baseline.read:
                lo = mid
            else:
                hi = mid
        chosen = hi
    result = solve(chosen)
    if not result.fits(baseline):
        chosen, result = None, baseline
    bound = max(lower_bound(value, price, rate, baseline) for price, value in seen.items())
    check(bound <= result.score(rate) <= baseline.score(rate), "inconsistent primal and dual bounds")
    return chosen, result, bound, len(seen)


def load_endpoints(path, samples):
    additions = defaultdict(list)
    for row in records(path):
        key = row["suite"], row["codec"]
        block = int(row["block"])
        kind, wide = row["kind"], int(row["wide"])
        check(key in samples and block in samples[key], "missing original block")
        actions = additions[key, block]
        check(kind in ("first", "last") and wide in (0, 1) and all(a.kind != kind for _, a in actions),
              "bad endpoint menu")
        kinds = {a.kind for a in samples[key][block]}
        check(("prefix" if kind == "first" else "suffix") in kinds
              and wide == int("whole" not in kinds) and 1 <= int(row["hits"]) < 256
              and 0 <= int(row["crc"]) < 2**32, "ineligible endpoint")
        variant = Action(kind, int(row["stored"]), int(row["source"]), int(row["calls"]))
        check(36 <= variant.stored <= 6171 and 0 <= variant.source <= 2048
              and variant.calls == int(variant.source > 0), "invalid endpoint cost")
        actions.append((wide, variant))
    return additions


def extend(frames, key, additions, mode):
    return [menu + [item for wide, item in additions[key, block]
                    if mode == "both" or item.kind == "last" or (mode == "window" and not wide)]
            for block, menu in frames.items()]


def local_guard(original, expanded, rate):
    def feasible(a, b):
        return b.kind in ("first", "last") and b.calls <= a.calls and b.stored <= a.stored \
            and b.stored + b.source <= a.stored + a.source

    return [min([a, *(b for b in menu if feasible(a, b))], key=lambda v: (v.cost(rate), v.calls))
            for a, menu in zip(original, expanded)]


def evaluate(menus, original, rate, caps, audit=None):
    @lru_cache(maxsize=3)
    def solver(price):
        return Oracle(menus, price)

    def solve(price, limit):
        value = total(solver(price).plan(limit))
        if audit:
            audit(rate, cap, "guard", price, limit, value)
        return value

    for cap in caps:
        before = original.plan(cap)
        base = total(before)
        raw = solver(rate).plan(cap)
        if audit:
            audit(rate, cap, "raw", rate, cap, total(raw))
        local = local_guard(before, menus, rate)
        check(total(local).fits(base), "local guard increased a coordinate")
        chosen, result, bound, probes = guarded(rate, base, solve)
        plan = solver(chosen).plan(base.calls) if chosen is not None else before
        check(total(plan) == result, "reconstruction drift")
        for method, selected in (("base", before), ("raw", raw), ("local", local), ("guard", plan)):
            value = total(selected)
            check(value.calls <= cap and value.score(rate) <= base.score(rate), "lost baseline")
            if method != "raw":
                check(bound <= value.score(rate), "invalid lower bound")
            counts = Counter(a.kind for a in selected)
            correction = method == "guard"
            yield [rate, cap, method, chosen if correction else rate, probes if correction else 0,
                   value.stored, value.read, value.calls, counts["first"], counts["last"],
                   value.score(rate), bound if correction else None]


def auditor(key, mode, menus, output):
    """Compare each scalar minimizer to the unrestricted call-count DP."""
    @lru_cache(maxsize=64)
    def costs(price):
        return dynamic(menus, price)

    def compare(rate, cap, method, price, limit, value):
        optimum = costs(price)[limit]
        check(value.calls <= limit and value.score(price) == optimum, "dynamic program disagreement")
        output.writerow([*key, mode, rate, cap, method, price, limit,
                         value.stored, value.read, value.calls, optimum])

    return compare


def run(samples, additions, output, audit_output=None):
    output.writerow(["suite", "codec", "variant", "rate", "cap", "method", "price", "probes",
                     "stored", "requested", "calls", "first", "last", "cost", "lower_bound"])
    if audit_output:
        audit_output.writerow(["suite", "codec", "variant", "rate", "cap", "method", "price", "limit",
                               "stored", "requested", "calls", "optimum"])
    for key, frames in sorted(samples.items()):
        expanded = {mode: extend(frames, key, additions, mode) for mode in VARIANTS}
        if audit_output:
            checks = {mode: auditor(key, mode, menus, audit_output) for mode, menus in expanded.items()}
        for rate in RATES:
            original = Oracle(frames.values(), rate)
            for mode, menus in expanded.items():
                caps = (len(frames) // 2, len(frames), 2 * len(frames))
                for row in evaluate(menus, original, rate, caps, checks[mode] if audit_output else None):
                    output.writerow([*key, mode, *row])
                sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("options", type=Path)
    parser.add_argument("endpoints", type=Path)
    parser.add_argument("--audit", type=Path, help="check every oracle call by quadratic DP")
    args = parser.parse_args()
    samples = load(args.options)
    with ExitStack() as stack:
        audit = None
        if args.audit:
            audit = csv.writer(stack.enter_context(args.audit.open("x")), lineterminator="\n")
        run(samples, load_endpoints(args.endpoints, samples), csv.writer(sys.stdout, lineterminator="\n"), audit)


if __name__ == "__main__":
    main()
