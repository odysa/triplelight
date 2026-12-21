"""Model-only two-by-two ablation for the registered three-way single-batch subset."""
from collections import Counter
import json

from role_checks import require
from role_cost import first, price, scalar, total
from role_payload_plan import Layout, PRIOR, digest, forecast, read
from role_payload_transfer import CONTROLS, remaining


def visit(layout, anchor, targets):
    discovery = set.union(anchor.bounds(), *(side.bounds() for side in targets))
    live = set(anchor.values)
    ranks = [(anchor, anchor.frames() - discovery)]
    for side in targets:
        needed = side.words(live)
        require(needed == side.select(live), "terminal exception")
        ranks.append((side, needed - discovery))
        live.intersection_update(side.values)
    seen = set(discovery)
    for side, blocks in ranks:
        require(not (seen & blocks) and not blocks & discovery and (side.frames() & discovery) <= side.edges(),
                "overlap outside cached endpoints")
        seen.update(blocks)
    return total(price(layout, discovery, ranks))


def alternative(layout, sequence):
    source, original = first(sequence)
    by_count = sorted(original, key=lambda p: len(p.values))
    opposite = list(reversed(original))
    counterfactual = {}
    for order, targets in (("original", original), ("by_count", by_count), ("opposite", opposite)):
        cursor = scalar(layout, [source] + targets)
        compressed = visit(layout, source, targets)
        counterfactual[order] = dict(probes=cursor["probes"], cursor=total(cursor["cost"]), direct=compressed)
        for attr in ("bytes", "reads"):
            require(compressed[attr] <= counterfactual[order]["cursor"][attr], "same-order bound")
    require(counterfactual["by_count"]["direct"] == total(forecast(layout, sequence, CONTROLS[-1], 0)["low"]),
            "registered window route")
    return counterfactual


def ablate(questions, layout):
    orders = []
    for terms in questions:
        if len(terms) == 3:
            sides = [layout.prefixes[k] for k in terms]
            if forecast(layout, sides, CONTROLS[-1], 0)["route"] == "window":
                orders.append(dict(terms=terms, **alternative(layout, sides)))
    totals = Counter(questions=len(orders))
    for case in orders:
        for policy in ("cursor", "direct"):
            base, chosen, other = (case[key][policy] for key in ("original", "by_count", "opposite"))
            best = min((base, other), key=lambda cost: (cost["bytes"], cost["reads"]))
            for key, value in (("original", base), ("by_count", chosen), ("oracle", best)):
                for field in ("bytes", "reads"):
                    totals[f"{policy}_{key}_{field}"] += value[field]
            for attr in ("bytes", "reads"):
                tag = "win" if chosen[attr] < base[attr] else "loss" if chosen[attr] > base[attr] else "tie"
                totals[f"{policy}_{attr}_{tag}"] += 1
        for order in ("original", "by_count"):
            for key in ("bytes", "reads"):
                reduction = case[order]["cursor"][key] - case[order]["direct"][key]
                totals[f"matched_{order}_{key}_saved"] += reduction
                totals[f"matched_{order}_{key}_wins"] += int(reduction > 0)
    return dict(digest=digest(orders), summary=totals)


def report():
    ordinary = read(PRIOR)
    layout = Layout(ordinary["setup"]["snapshot"])
    previous = [q["terms"] for q in ordinary["registration"]["queries"]]
    return dict(primary=ablate(previous, layout), census=ablate(remaining(), layout))


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
