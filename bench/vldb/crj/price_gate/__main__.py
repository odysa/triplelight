"""Read only the pinned public receipts. No graph, transcript or query execution."""

import argparse
from fractions import Fraction
from itertools import combinations
import json

from ..prefixes import prices
from ..prefixes.capture import LARGE, POLICIES
from ..prefixes.report import check, natural
from .bounds import adverse, bounds
from .lottery import ratio


def schedules(case):
    """Keep the observed alternatives apart from unrecorded scalar minimizers."""
    result = {p: {} for p in POLICIES}
    for name, pin in prices.PINS.items():
        raw = (prices.CUTS / name).read_bytes()
        check(prices.digest(raw) == pin, "different posting archive")
        for row in map(json.loads, raw.splitlines()):
            if row["id"] != case:
                continue
            policies = result[row["model"]]
            for key in ("memo", "union"):
                schedule = row[key]
                point = schedule["events"], schedule["items"]
                label = f"weighted-{row['alpha']}" if key == "union" and "alpha" in row else key
                check(all(map(natural, point)) and policies.setdefault(label, point) == point,
                      "changed fixed schedule")
    return result


def comparison(entry, policies):
    quotes = {p: entry["prices"][k]["historical_opt"] for k, (p, b) in prices.PRICES.items() if b}
    u = entry["prices"]["cells"]["historical_opt"]
    r = max(entry["sources"], entry["targets"])
    check(set(policies) == {"memo", "union", "weighted-1", "weighted-4", "weighted-16"}
          and all(u <= y <= x <= r * y and all(x + p * y >= c for p, c in quotes.items())
                  for x, y in policies.values()), "inconsistent historical controls")
    gate = bounds(quotes, u, r)
    floors, groups = gate["floors"], gate["supports"]
    check(u > 0, "no priced requests")
    # Choose two quotes before seeing their minimizers. Lottery weights
    # may depend on the actual recovered counts but never on future prices.
    upper, pair = min((adverse({p: groups[p] for p in pair}, floors)[0], pair)
                      for pair in combinations(groups, 2))
    best_e, best_u = (min(axis) for axis in zip(*policies.values(), strict=True))
    better = [p for p, (first, last) in groups.items() if first[0] < best_e and last[1] < best_u]
    return dict(**gate, quotes=quotes, price_pair=pair, pair_lottery_upper=upper,
                strictly_better_on_both=better, recorded_controls=policies,
                recorded_worst_ratios={k: ratio(point, floors) for k, point in policies.items()},
                demand_sha256=entry["demand_sha256"], trace_sha256=entry["trace_sha256"])


def archive(case):
    cuts, controls = prices.catalog(), schedules(case)
    check(all((p, case) in cuts for p in POLICIES), "unregistered case")
    return dict(case=case, source="historical_scalar_optima", allocations_recovered=False,
                coordinate_order=["events", "cells"],
                policies={p: comparison(cuts[p, case], controls[p]) for p in POLICIES})


def exact(value):
    if isinstance(value, Fraction):
        return str(value)
    raise TypeError("unexpected value")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--case", default=LARGE)
    print(json.dumps(archive(cli.parse_args().case), indent=2, default=exact))
