"""Re-solve, compare all routes and report endpoint brackets and unsuccessful controls."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from audit_pack import require, same
from causal_study import POLICIES
from credit_study import FILE as ALIGNMENT, collect, read


FILE = ALIGNMENT.with_name("credit.json.gz")


def metrics(result, policy, strict, peak):
    initial = result["initial"]
    fixed = result["fixed"]["work"]
    best = result["optimal"]["work"]
    small = result["minimum_peak"]["work"]
    z, r, x = result["ranks"]
    count = len(result["optimal"]["path"])
    room = result["room"]
    out = Counter(dict(schedules=1, openings=count, active=int(count > 0),
                       initial_d=initial[0], initial_v=initial[1], fixed_d=fixed[0], fixed_v=fixed[1],
                       optimal_d=best[0], optimal_v=best[1], submissions=x,
                       high_rank=z, unit_rank=r, paired_spend=x-r,
                       room_growth=int(small[2] > peak), added_bytes=small[2]-peak,
                       over_limit=int(small[2] > policy.ceiling),
                       limit_excess=max(0, small[2]-policy.ceiling), excess_32=int(small[2]-peak>32),
                       loses_if_small=int(small[0]>best[0]), smaller_d=small[0], smaller_v=small[1],
                       original_fits=int(initial[2] <= policy.ceiling), unspent=result["final"]-x,
                       aligned_improved=int(best[0] < fixed[0]),
                       scalar_before=int(count>0 and fixed[0] == 0),
                       scalar_now=int(count>0 and best[0] == 0)))
    for tier in (0, 32, 48):
        out[f"room_{tier}"] += int(count>0 and room == tier)
    for name, route in zip(("neutral", "reserve", "declared"),
                           (*result["greedy"], result["greedy"][strict]), strict=True):
        d, v, _, _ = route["work"]
        bad = route["violations"]
        out[f"{name}_unsafe"] += bool(bad)
        out[f"{name}_violations"] += len(bad)
        out[f"{name}_early"] += any(i < 169 for i, _ in bad)
        if not bad:
            out[f"{name}_safe"] += 1
            out[f"{name}_d"] += d
            out[f"{name}_v"] += v
            out[f"{name}_costly"] += d > best[0]
            out[f"{name}_gap_d"] += d - best[0]
            out[f"{name}_gap_v"] += v - best[1]
    return out


def summary(data):
    positive = Counter(tuple(tag[1:]) for tag, (saved, copied, credit, _), u, e in data["rows"]
                       if tag[2] and credit and saved > copied)
    require(sum(n == 2 for n in positive.values()) == 51, "wrong paired positives")
    output = defaultdict(Counter)
    for tag, (saved, copied, credit, peak), u, e in data["rows"]:
        order, h, gate, index = tag
        policy = POLICIES[index]
        strict = int(credit > 0)
        labels = ["all", order, f"gate_{gate}", f"window_{h}", policy.calls,
                  f"gate_{gate}_{policy.calls}", "strict" if strict else "neutral",
                  "gated" if gate else "matched"]
        if gate and strict and saved > copied:
            labels += ["positive", f"positive_{order}", f"positive_{policy.calls}"]
            if positive[tuple(tag[1:])] == 2:
                labels += ["common", f"common_{order}", f"common_{policy.calls}"]
        for endpoint, plan in (("U", u), ("E", e)):
            counters = metrics(plan, policy, strict, peak)
            for label in labels:
                output[f"{label}_{endpoint}"].update(counters)
        if u["optimal"]["path"]:
            for metric, low, high in (
                ("scalar", e["room"], u["room"]),
                ("two", e["room"] - 32, u["room"] - 32),
                ("unchanged", e["minimum_peak"]["work"][2] - peak,
                 u["minimum_peak"]["work"][2] - peak),
                ("fits", e["minimum_peak"]["work"][2] - policy.ceiling,
                 u["minimum_peak"]["work"][2] - policy.ceiling),
            ):
                group = "guaranteed" if high <= 0 else "excluded" if low > 0 else "uncertain"
                for label in labels:
                    output[f"{label}_brackets"][f"{metric}_{group}"] += 1
    for order, expected in (("corpus", 138), ("reverse", 114)):
        require(output[f"positive_{order}_U"]["schedules"] == expected, "wrong positives")
    require(output["all_U"]["openings"] == 54870 and output["all_U"]["fixed_d"] == 50586,
            "changed alignment control")
    return dict(output)


def replay(data):
    expected = collect()
    require(same(expected, data), "changed evidence")
    return summary(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=FILE)
    print(json.dumps(replay(read(parser.parse_args().archive)), indent=2, sort_keys=True))
