"""Exhaustive *predictions* for all 1,087 novel orders. No measured data is used."""
import argparse
from collections import Counter
from fractions import Fraction
import json

from role_checks import require
from role_cost import total
from role_payload_plan import Layout, PRIOR, digest, forecast, read
from role_payload_transfer import CONTROLS, remaining, select


def crossover(extra_bytes, extra_calls):
    """Ranges of nonnegative bytes per call for a strictly cheaper physical request."""
    if extra_calls == 0:
        return ["all"] if extra_bytes < 0 else ["tie" if extra_bytes == 0 else "none"]
    if extra_calls < 0 and extra_bytes < 0:
        return ["all"]
    if extra_calls > 0 and extra_bytes >= 0:
        return ["none"]
    threshold = Fraction(-extra_bytes, extra_calls)
    return ["above" if extra_calls < 0 else "below", threshold.numerator, threshold.denominator]


def difference(cost, reference):
    keys = ("bytes", "reads", "misses")
    return {key: cost[key] - reference[key] for key in keys}


def rows(layout):
    transferred = set(select())
    for terms in remaining():
        sides = [layout.prefixes[key] for key in terms]
        scalar, hybrid, fence = CONTROLS
        baseline = forecast(layout, sides, scalar, 0)
        reference = total(baseline["low"])
        for arm in (hybrid, fence):
            cold = forecast(layout, sides, arm, 0)
            warm = forecast(layout, sides, arm, 1)
            require(cold["route"] == warm["route"], "model expects repeat to preserve route")
            initial, repeat = (total(row["low"]) for row in (cold, warm))
            diff = difference(initial, reference)
            next_bytes, next_reads = repeat["bytes"], repeat["reads"]
            yield dict(policy=arm.policy, keys=terms, width=len(terms), route=cold["route"],
                       transfer=terms in transferred, wanted=cold["wanted"], owner=cold["owner"],
                       scalar=reference, first=initial, repeat=repeat, delta=diff,
                       probes=cold["probes"] - baseline["probes"],
                       cold_price=crossover(diff["bytes"], diff["reads"]),
                       paired_price=crossover(diff["bytes"] + next_bytes, diff["reads"] + next_reads))


def summarize(orders):
    groups = {}
    for row in orders:
        arm = row["policy"]
        for key in (arm, f'{arm}-{row["width"]}-{row["route"]}'):
            totals = groups.setdefault(key, Counter())
            totals["orders"] += 1
            totals["admissions"] += int(row["route"] != "scalar")
            totals["delta_probes"] += row["probes"]
            for name, field in (("scalar", "scalar"), ("first", "first"), ("repeat", "repeat")):
                for attr in ("bytes", "reads"):
                    totals[f"{name}_{attr}"] += row[field][attr]
            for phase, extra in (("cold", 0), ("paired", 1)):
                for attr in ("bytes", "reads"):
                    d = row["delta"][attr] + extra * row["repeat"][attr]
                    effect = "win" if d < 0 else "loss" if d > 0 else "tie"
                    totals[f"{phase}_{attr}_{effect}"] += 1
                totals[f'{phase}_price_{row[phase + "_price"][0]}'] += 1
    return groups


def study(detail=False):
    graph = Layout(read(PRIOR)["setup"]["snapshot"])
    orders = list(rows(graph))
    require(len(orders) == 2174, "wrong census size")
    return dict(predictions=digest(orders), summary=summarize(orders), **(dict(orders=orders) if detail else {}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail", action="store_true")
    args = parser.parse_args()
    print(json.dumps(study(args.detail), sort_keys=True, indent=2))
