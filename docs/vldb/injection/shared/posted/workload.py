"""Retrospective no-prior pair replay, retaining recorded scalar charges separately."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from . import cover, score
from .. import core, replay
from ...factor_span import require
from ....cardinality.capture import canonical

PIN = "e82266fa74912aa5fb9326a8316eec24ed84d644"
ledger = replay.ledger


def price(group, labels, prices, fees):
    exposed = core.factors(group[k] for k in labels)
    return dict(probes=len(labels), first_use=len(exposed), posted=sum(prices[x] for x in exposed),
                scalar=sum(fees[k] for k in labels))


def graph_totals(group, values, prices, fees, baselines):
    graph = cover.Cover(group, prices)
    optimum = score.optimal(graph, values)
    results, stats, trace = score.outcomes(graph, values, optimum, exact_rows=group)
    stats.update(groups=1, labels=len(group), centers=len(graph.centers), repairs=len(graph.repairs),
                 sponsors=len(graph.sponsors), overlap=sum(map(len, graph.groups.values())) > len(graph.outside),
                 initially_outside=len(graph.outside), optional=len(prices) - len(optimum),
                 optional_outside=len(graph.outside - optimum))
    methods = {}
    for policy in ("all", "optimum", "stable", "closure"):
        labels = baselines[policy]
        require(core.recover(group, labels) == values, "baseline inference")
        methods[policy] = Counter(price(group, labels.keys(), prices, fees))
    require(methods["optimum"]["posted"] == graph.cost(optimum), "nonoptimal oracle")
    for exposed, distribution in results.items():
        labels = [k for k, row in graph.rows.items() if row <= exposed]
        values = price(group, labels, prices, fees)
        for name, mass in distribution.items():
            methods.setdefault(name, Counter()).update({k: mass*v for k, v in values.items()})
    require(all(m["posted"] >= methods["optimum"]["posted"] and
                m["scalar"] >= methods["optimum"]["scalar"] for m in methods.values()), "undercut certificate")
    return methods, stats, trace


def summarize(groups, answers, all_prices, fees, fixed):
    methods = {}
    totals = Counter()
    decisions = sha256()
    refused = []
    for group in groups:
        values = {k: answers[k] for k in group}
        prices = {x: all_prices[x] for x in core.factors(group.values())}
        try:
            baselines, _ = replay.options(group, {}, values, fees)
            costs, stats, trace = graph_totals(group, values, prices, fees, baselines)
        except ValueError as exc:
            if str(exc) not in {"activation budget", "state limit", "outside limit"}:
                raise
            refused.append(dict(reason=str(exc), labels=len(values), scalar=sum(fees[k] for k in group),
                                sha256=sha256(canonical(sorted(group))).hexdigest()))
            continue
        for policy, measures in costs.items():
            methods.setdefault(policy, Counter()).update(measures)
        decisions.update(canonical([sorted(group.items()), sorted(prices.items()), trace,
                                    {k: sorted(m) for k, m in baselines.items()}]))
        totals.update(stats)
    require(sum(r["labels"] for r in refused) + totals["labels"] == len(answers), "missing group")
    for amounts in methods.values():
        amounts.update(total_scalar=amounts["scalar"] + fixed)
    return dict(stats=totals, trace=decisions.hexdigest(), scores=methods, refused=refused)


def evaluate(forms, shapes, observed, fees, *, controls=frozenset(), failures=0):
    catalog = {k: v for k, v in observed.items() if k not in controls}
    accepted, values, scope = ledger.extract(forms, catalog)
    eligible = {k: row for k, row in accepted.items() if len(set(row)) <= 2}
    answers = {k: values[k] for k in eligible}
    withheld = observed.keys() - eligible.keys()
    fixed = failures + sum(fees[k] for k in withheld)
    scope.update(controls=len(controls), wider=len(accepted) - len(eligible), pairs=len(eligible),
                 fixed_successes=len(withheld), fixed_debit=fixed, failure_debit=failures,
                 input_debit=failures + sum(fees.values()))
    groups = list(ledger.space.groups(eligible))
    vertices = core.factors(eligible.values())
    prices = dict(unit=dict.fromkeys(vertices, 1), atoms={x: len(shapes[x]) for x in vertices})
    return dict(scope=scope, input_sha256=sha256(canonical([eligible, answers])).hexdigest(),
                first_use=len(vertices), prices=dict(Counter(prices["atoms"].values())),
                scenarios={name: summarize(groups, answers, weights, fees, fixed)
                           for name, weights in prices.items()})


def panel(source):
    corpus, syntax = ledger.bounds.corpus(source)
    forms, shapes = ledger.factor_forms.compile_all(corpus)
    observed = ledger.factor_products.measured()
    all_answers = evaluate(forms, shapes, observed, dict.fromkeys(observed, 1))
    terminal, _, controls, data = ledger.diagnostic()
    receipt, _, _ = ledger.volume_checked.verify(ledger.volume_io.EVIDENCE)
    _, attempts = ledger.volume_comparison.collect(ledger.volume_io.EVIDENCE, receipt)
    debit = replay.scores.timeline.debit
    fees = {row["key"]: debit(row) for row in attempts if row["status"] == "count"}
    lost = sum(debit(row) for row in attempts if row["status"] != "count")
    require(len(terminal) == 408 and len(controls) == 24 and len(observed) == 2377, "response scope")
    require(fees.keys() == terminal.keys() and sum(fees.values()) + lost == data["all_debit"],
            "changed path debit")
    path = evaluate(forms, shapes, terminal, fees, controls=controls, failures=lost)
    return dict(format="posted-workload-v1", plan=PIN, syntax=syntax,
                historical=data, all_answers=all_answers, paths=path)


def serialize(x):
    if not isinstance(x, Fraction):
        raise TypeError(f"unexpected value of type {type(x)}")
    return x.numerator if x.denominator == 1 else score.ratio(x)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    print(json.dumps(panel(cli.parse_args().source), default=serialize, sort_keys=True, indent=2))
