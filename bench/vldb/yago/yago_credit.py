"""Price a credited fixed source edge with and without one shared continuation."""
import argparse
from dataclasses import asdict
from fractions import Fraction
from itertools import product
import json
from pathlib import Path

from yago_anchor import count_product, index, minimum_rectangle
from yago_family import load, probes_at, relations, term_order
from yago_profile import BUDGET
from yago_scope import PREVIOUS, groups, marker
from yago_source import require
from yago_sweep import verify
from oracle.credit import breakpoints, credited_count
from oracle.cut import Certificate, FREE
from oracle.graph import complete, offline

PAID = PREVIOUS.parent / "system-yago-v3"
RATES = tuple(map(Fraction, ("1/16", "1/8", "1/4", "1/2", "2/3", "3/4", "1")))
ORDERS = ("plain", "matched")


def schedules():
    yield "credit", Fraction(0), False, False
    for label, lockstep, frontload in [("simultaneous", True, False), ("simultaneous_lead", True, True)]:
        yield label, Fraction(1), lockstep, frontload
    for rate in RATES:
        yield str(rate), rate, False, False
        yield str(rate) + "_lead", rate, False, True


def expanded(graph, left, right, anchor, answer, choices):
    """Reconstruct every two-column cut independently using dense certificates."""
    full = offline(graph, product(left, right), True, False, max_events=BUDGET, max_cells=BUDGET)
    require(sum(full.decisions.values()) == answer, "wrong expanded count")
    reverse = {t: complete(t, graph.reverse, BUDGET).arrivals.get(anchor) for t in right}
    route = complete(anchor, graph.forward, BUDGET)
    levels = [0] + sorted(route.arrivals[t] for t in right if t in route.arrivals and t != anchor)
    require(levels == [plan.shared for plan in choices], "incomplete continuation candidates")
    for plan in choices:
        demands = {}
        for (s, t), cert in full.one_sided.items():
            if t == anchor or route.arrivals.get(t, BUDGET + 1) <= plan.shared:
                cert = FREE
            elif reverse[t] is not None:
                cert = Certificate.witnesses(cert.points[-1][0], min(reverse[t], cert.points[0][1]))
            require(cert.decided(plan.forward[s], plan.reverse[t]), "infeasible credited allocation")
            demands[s, t] = cert
        require(verify(demands, right)["cost"] == plan.cost - plan.shared, "different charged optimum")


def check_cost(trial, prices, rate, answer):
    require(0 <= trial["fixed_count"] + trial["reverse_count"] + trial["shared_count"]
            <= trial["count"] == answer, "bad credited count")
    work = trial["work"]
    require(2 * trial["paired_rounds"] + trial["shared_steps"] == work, "wrong accounting")
    require(trial["prepaid"] <= trial["shared_steps"] and trial["scanned"] <= work, "bad event measures")
    if rate:
        p, q = rate.numerator, rate.denominator
        priced = min(p * (opt["cost"] - opt["shared"]) + q * opt["shared"] for opt in prices)
        require(work * p * q <= (2 * q + p) * priced, "price envelope violated")
        require(min(opt["cost"] for opt in prices) <= work, "cost below optimum")
    else:
        require(not trial["shared_steps"] and prices[0]["cost"] <= work <= 2 * prices[0]["cost"],
                "invalid source-only charge")


def fixed_only(graph, left, right, anchor, answer):
    """Keep just the BGP's direct t=A proof. Plain order avoids rematching after removal."""
    fixed = sum(left.values()) * right.get(anchor, 0)
    residual = {t: weight for t, weight in right.items() if t != anchor}
    run = count_product(graph, left, residual, k=0, matching=False)
    best = minimum_rectangle(graph, left, residual, max_events=BUDGET)
    require(fixed + run.count == answer and best.cost <= run.work <= 2 * best.cost, "fixed-only control")
    return dict(fixed=fixed, remainder=run.count, work=run.work, cost=best.cost)


def measure(graph, left, right, anchor, answer):
    choices = list(breakpoints(graph, left, right, anchor, max_events=BUDGET))
    if len(right) == 2:
        expanded(graph, left, right, anchor, answer, choices)
    prices = [dict(shared=c.shared, cost=c.cost, forward=sum(c.forward.values()),
                   reverse=list(c.reverse.values())) for c in choices]
    runs = {}
    for name, rate, lockstep, frontload in schedules():
        attempts = {}
        for order in ORDERS:
            trial = credited_count(graph, left, right, anchor, rate=rate, lockstep=lockstep,
                                   frontload=frontload, matching=order == "matched")
            attempts[order] = dict(work=trial.work, **asdict(trial))
            check_cost(attempts[order], prices, rate, answer)
        runs[name] = attempts
    return prices, runs


def profile(root, output):
    edges, graph = load(root)
    ranks = term_order(edges)
    paid = index(PAID / "profiles.jsonl")
    output.mkdir(mode=0o700)
    with (output / "credit.jsonl").open("x") as log:
        for group, folder, choose in groups(PAID):
            queries = probes_at(folder)
            require(all(queries[k] == q for k, q, *_ in choose(edges)), "queries changed")
            for label, paths, left, right in relations(edges, choose):
                previous = paid[label]
                require(previous["group"] == group and previous["nt"] == graph["sha256"], "different graph")
                anchor = ranks[marker(queries[label])]
                answer = previous["profile"]["answer"]
                prices, runs = measure(paths, left, right, anchor, answer)
                require(prices[0]["cost"] <= previous["costs"]["marker"], "credit increased offline work")
                fixed = fixed_only(paths, left, right, anchor, answer)
                record = dict(label=label, group=group, nt=graph["sha256"], answer=answer,
                              prices=prices, runs=runs, fixed_only=fixed)
                print(json.dumps(record, sort_keys=True), file=log, flush=True)
                print(label, [item["cost"] for item in prices], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    profile(args.root, args.output)
