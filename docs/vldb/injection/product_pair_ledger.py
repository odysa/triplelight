"""Exact width-two virtual request and recorded operation counts. No engine is run."""
import argparse
from collections import Counter
from fractions import Fraction
from functools import cache
from hashlib import sha256
import json
from pathlib import Path

from . import product_ledger as ledger, product_pair_check as check, product_pair_order as pair
from . import product_probes as probes, product_space as space, product_timeline as timeline
from .factor_span import require
from .product_exhaust import fractions
from ..cardinality.capture import canonical
from prepare import digest


def close(group, values, known):
    player = pair.initial(group)
    history = {k: values[k] for k in sorted(known)}
    for k, v in history.items():
        player.observe(k, v)
    while len(keys := pair.options(player)) == 1:
        key = keys[0]
        history[key] = values[key]
        player.observe(key, values[key])
    if not keys:
        require(probes.recover(group, history) == values, "changed final answers")
    return player, history, keys


def summarize(group, values, prices, known):
    """Solve the exact finite race via scalar transcript sets and a fixed initial graph."""
    player, history, choices = close(group, values, known)
    initial = history.keys() - known
    forced = (len(initial), sum(prices[k] for k in initial), 0)
    labels = ("unary_first", "uniform_pairs", "endpoint_ties", "label_ties")
    checks = dict(after_closure=len(choices), forced=len(initial), price=forced[1])
    if not choices:
        return dict.fromkeys(labels, forced), checks
    sets = {k: player.support[k] for k in choices}
    n = len(set().union(*sets.values()))
    require(n <= 8 and all(len(x) == 2 for x in sets.values()), "enumeration budget or width")
    aliases = len(player.pending) - len(choices)
    checks.update(competing=1, positive_pairs=sum(values[k] > 0 for k in choices),
                  single_star=int(bool(set.intersection(*map(set, sets.values())))),
                  all_private=int(not aliases and pair.indispensable(sets)), aliases=aliases)
    weights = {label: check.distribution(tuple(sorted(sets.items())), label == "label_ties")
               for label in labels[2:]}

    @cache
    def solve(paid):
        _, reached, options = close(group, values, paid)
        bought = reached.keys() - paid
        base = [len(bought), sum(prices[k] for k in bought), 0]
        means = {name: base.copy() for name in labels}
        if not options:
            return means
        require(sets.keys() >= set(options), "unexpected new choice")
        branches = {k: solve(frozenset(reached) | {k}) for k in options}
        for label in labels:
            if label == "unary_first":
                rates = {options[0]: 1}
            elif label == "uniform_pairs":
                rates = dict.fromkeys(options, 1)
                means[label][2] = 1
            else:
                rates = {k: weights[label][k] for k in options}
                means[label][2] = 1 / sum(rates.values())
            scale = Fraction(1, sum(rates.values()))
            for k, rate in rates.items():
                count, debit, draws = branches[k][label]
                for j, cost in enumerate((count + 1, debit + prices[k], draws)):
                    means[label][j] += rate * scale * cost
        return means

    result = solve(frozenset(known))
    checks["states"] = solve.cache_info().misses
    solve.cache_clear()
    return result, checks


def policies(group, values, prices, known):
    unit = {k: int(k not in known) for k in group}
    weights = {k: prices[k] * unit[k] for k in group}
    methods = {}
    for name, costs in [("unit_optimal", unit), ("price_optimal", weights)]:
        _, certificate = ledger.certificate(group, values, costs)
        methods[name] = certificate.keys() - known.keys()
    rank = len(methods["unit_optimal"])
    require(rank == len(methods["price_optimal"]), "conditional rank")
    priority = space.schedule({frozenset(t) for t in group.values()})[0]
    for method, config in [("order", dict(order=True)), ("minimal", {}), ("priority", dict(priority=priority))]:
        paid = probes.run(group, values.__getitem__, initial=known, **config)
        require(probes.recover(group, known | paid) == values, "policy reconstruction")
        methods[method] = paid.keys()
    totals = {name: (len(keys), sum(prices[k] for k in keys), 0) for name, keys in methods.items()}
    race, checks = summarize(group, values, prices, known.keys())
    totals.update(race)
    for count, debit, _ in totals.values():
        require(count >= rank and debit >= totals["price_optimal"][1], "below optimum")
    if not known:
        for name in ("label_ties", "endpoint_ties"):
            require(totals[name][0] <= pair.bound(len(group), rank), "exceeded width-two ceiling")
    checks["avoidable"] = len(group) - len(known) - rank
    checks["groups"] = 1
    return totals, checks


def encode(row, fixed=0):
    return {k: fractions(v) for k, v in zip(("requests", "price", "draws", "total_price"),
                                            (*row, fixed + row[1]), strict=True)}


def measure(forms, observed, prices, *, prior=None, controls=(), total=None):
    earlier = prior or {}
    require(all(earlier[k] == observed[k] for k in earlier.keys() & observed.keys()), "prior mismatch")
    catalog, values, details = ledger.extract(forms, observed | earlier)
    eligible = {k: term for k, term in catalog.items() if len(set(term)) <= 2}
    unknown = (eligible.keys() & observed.keys()) - earlier.keys() - set(controls)
    fixed = total - sum(prices[k] for k in unknown) if total is not None else 0
    stats = Counter(eligible=len(eligible), excluded_width=len(catalog) - len(eligible),
                    targets=len(unknown), fixed=fixed, observations=len(observed), earlier=len(earlier),
                    controls=len(controls), fixed_successes=len(observed) - len(unknown))
    signature = sha256()
    summary = {}
    for group in space.groups(eligible):
        if unknown.isdisjoint(group):
            continue
        selected = {k: values[k] for k in group}
        known = {k: values[k] for k in group if k not in unknown}
        prices_local = {k: prices[k] if k in unknown else 0 for k in group}
        totals, checks = policies(group, selected, prices_local, known)
        stats.update(checks)
        for name, row in totals.items():
            current = summary.setdefault(name, [0, 0, 0])
            for j, amount in enumerate(row):
                current[j] += amount
        signature.update(canonical([sorted(group.items()), checks,
                                    {k: encode(v) for k, v in totals.items()}]))
    return dict(inputs=details, eligible=stats, responses_sha256=digest(canonical(values)),
                stages_sha256=signature.hexdigest(), observed_demand=sum(prices[k] for k in unknown),
                policies={k: encode(v, fixed) for k, v in summary.items()})


def panel(source):
    cases, syntax = ledger.bounds.corpus(source)
    forms = ledger.factor_forms.compile_all(cases)[0]
    measured = ledger.factor_products.measured()
    small, _, controls, info = ledger.diagnostic()
    receipt, _, _ = ledger.volume_checked.verify(ledger.volume_io.EVIDENCE)
    _, attempts = ledger.volume_comparison.collect(ledger.volume_io.EVIDENCE, receipt)
    prior = ledger.projection_report.evidence()[0]["diagnostic"]
    work = {e["key"]: timeline.debit(e) for e in attempts if e["status"] == "count"}
    fixed = sum(timeline.debit(e) for e in attempts if e["status"] != "count")
    total = info["all_debit"]
    require(work.keys() == small.keys() and fixed + sum(work.values()) == total
            and set(controls) <= prior.keys(), "changed diagnostic debit")
    return dict(format="wd-product-pair-ledger-v1", syntax_sha256=syntax,
                capture=ledger.volume_checked.RECEIPT, diagnostic=info, failed_debit=fixed,
                measured=measure(forms, measured, dict.fromkeys(measured, 1)),
                selected=measure(forms, small, work, total=total),
                retained=measure(forms, small, work, controls=controls, total=total),
                retained_prior=measure(forms, small, work, prior=prior, controls=controls, total=total))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(json.dumps(panel(parser.parse_args().source), sort_keys=True, indent=2))
