"""Price the cheapest legal root separately for every observed equality and gap."""

from collections import Counter
from functools import lru_cache
from itertools import accumulate
import json
from typing import NamedTuple

from . import role_leaf as leaf, role_leaf_check as checks, role_leaf_profile as policy
from . import role_regret_profile as prices
from .role_costs import require

PIN = "b70e1f091861566035e3f895c75e615a3cc7d766688f25d685bd2cbe4318dd42"


class Cost(NamedTuple):
    uniform: int
    floor: tuple


def optimum(live, deadlines, weights):
    """Return a histogram optimum and a vector of individual minima over all legal trees."""
    n = live.bit_length()
    require(live & 1 and len(weights) == len(deadlines) == 2 * n + 1, "inconsistent interval")
    mass = [0, *accumulate(weights)]

    @lru_cache(maxsize=None)
    def visit(lo, hi, spent):
        a, b = 2 * lo, 2 * hi + 1
        if not live & ((1 << hi) - (1 << lo)):
            return Cost(0, (0,) * (b - a))
        if min(deadlines[a:b]) <= spent:
            return None
        best = None
        for pivot in range(lo, hi):
            left = visit(lo, pivot, spent + 1)
            if left is None:
                continue
            right = visit(pivot + 1, hi, spent + 1)
            if right is None:
                continue
            price = mass[b] - mass[a] + left.uniform + right.uniform
            floors = tuple(t + 1 for t in left.floor + (0,) + right.floor)
            if best is None:
                best = Cost(price, floors)
            else:
                best = Cost(min(price, best.uniform), tuple(map(min, floors, best.floor)))
        return best

    result = visit(0, n, 0)
    visit.cache_clear()
    return result


def group(records, family):
    counts = Counter()
    groups = {}
    traffic = json.loads(policy.hull.pulses.calls.threshold.PACKET.read_bytes())
    for name, rows in records[family].items():
        for sample, description in zip(rows, traffic[family][name], strict=True):
            # Stream has precisely the same ordered outcomes as Marks.
            factor = 2 if description.split()[0] == "Marks" else 1
            counts["requests"] += factor
            for n, m, y, _, f, v, mult in policy.hull.pulses.outcomes(sample):
                frequency = mult * factor
                if not n:
                    counts["short"] += frequency
                    counts["short_fixed"] += f * frequency
                    counts["short_floor"] += int(m > 0) * frequency
                    continue
                require(n <= 16 or family == "extras", "unexpected wide observed lookup")
                counts["long"] += frequency
                histogram = groups.setdefault((n, m, v), [0] * (2 * m + 1))
                histogram[y] += frequency
    return counts, groups


def run():
    pulses = policy.hull.pulses
    records = pulses.payload()
    pulses.verify(records)
    archive = (json.dumps(records, sort_keys=True, indent=2) + "\n").encode()
    pin = policy.hull.digest(archive)
    body = policy.PACKET.read_bytes()
    require(policy.hull.digest(body) == PIN, "changed comparison schedule")
    old = json.loads(body)
    require(old["inputs"] == pin, "different mask observations")
    base = old["groups"]["panels"]
    counts, groups = group(records, "panels")
    counts["shapes"] = len(groups)
    require(
        counts["short"] + counts["long"] == base["calls"] and counts["requests"] == base["n"] == 1248,
        "population mismatch",
    )
    by_policy = {"guard": Counter(), "dynamic_only": Counter(), "relax_below": Counter()}
    for (n, m, v), weights in groups.items():
        guard = [z for z, _ in checks.budgets(n, m)]
        older = prices.paths(n, m)[0]
        baseline = [prices.gap(older, y + 2 * (n - m)) if y or n == m else 3 for y in range(2 * m + 1)]
        relaxed = baseline.copy()
        if n > m:
            relaxed[0] = m
        if leaf.forced(n, m, v):
            counts["forced_below"] += weights[0] + weights[1]
        for rule, caps in (("guard", guard), ("dynamic_only", baseline), ("relax_below", relaxed)):
            answer = optimum(v, caps, weights)
            require(answer is not None, "infeasible cap")
            total = sum(x * w for x, w in zip(answer.floor, weights, strict=True))
            costs = by_policy[rule]
            costs["individual"] += total
            costs["one_tree"] += answer.uniform
            if leaf.forced(n, m, v):
                costs["individual_forced"] += total
                costs["one_tree_forced"] += answer.uniform
            if rule == "guard":
                require(
                    answer.floor[0] == answer.floor[1] == 1 + int(leaf.forced(n, m, v)),
                    "different low obstruction",
                )
    controls = dict(first_key=policy.price(base), clipped=base["clipped"], dense=base["dense"])
    for rule, costs in by_policy.items():
        costs["floor"] = costs["individual"] + counts["short_floor"]
        costs["fixed_short"] = costs["one_tree"] + counts["short_fixed"]
        costs["floor_gap"] = costs["floor"] - controls["clipped"]
        costs["tree_gap"] = costs["fixed_short"] - controls["clipped"]
        reference = controls["first_key"] if rule == "guard" else controls["clipped"]
        require(
            costs["individual"] <= costs["one_tree"] and costs["fixed_short"] <= reference,
            "unattainable bound",
        )
    hard, easy = by_policy["guard"], by_policy["relax_below"]
    require(
        hard["floor_gap"] > 0 and easy["tree_gap"] <= by_policy["dynamic_only"]["tree_gap"],
        "changed budget separation",
    )
    return dict(inputs=pin, control_sha256=PIN, ordinary=counts, prices=by_policy, controls=controls)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
