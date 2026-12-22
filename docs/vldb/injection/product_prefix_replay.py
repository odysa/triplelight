"""Score a cost-blind mandatory prefix on the entire recorded path assignment."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import product_forecast as forecast, product_ledger as ledger, product_mandatory as logic
from . import product_prefix as policy, product_probes as probes, product_timeline as timeline
from .factor_span import require
from ..cardinality.capture import canonical
from prepare import digest

PLAN = "e83880d9a7b9bdb0688e08533082dd2ffd7d2195"


def products(forms, keys):
    rows, copies = {}, {}
    for k in sorted(keys):
        row = forms.get(k)
        if row and len(row) == 1:
            (term, weight), = row.items()
            if term:
                rows[k] = term
                copies[k] = weight
    return rows, copies


def normalize(rows, copies, data):
    result = {}
    for k in sorted(data.keys() & rows.keys()):
        value, remainder = divmod(data[k], copies[k])
        require(not remainder, "wrong branch multiplicity")
        result[k] = value
    return result


def structure(forms, keys, prior):
    rows, copies = products(forms, keys)
    known = normalize(rows, copies, prior)
    result = Counter(inputs=len(keys), grammar=len(rows), outside=len(keys) - len(rows), observed=len(known))
    width = Counter()
    for group in ledger.space.groups(rows):
        earlier = {k: known[k] for k in group if k in known}
        if len(earlier) == len(group):
            continue
        state = logic.classify(group, earlier)
        width.update(len(set(t)) for k, t in group.items() if k not in earlier)
        result.update(groups=1, compulsory=len(state.necessary), implied=len(state.implied),
                      optional=len(state.optional), positive_witness=len(state.omittable_positive),
                      zero_witness=len(state.omittable_zero), splits=state.stats.get("rank_splits", 0))
        if not prior and all(len(set(t)) <= 2 for t in group.values()):
            good = policy.star_forest(group)
            result.update(pair_groups=1, pair_rows=len(group), star_groups=good, star_rows=len(group) * good)
    require(result["grammar"] == result["observed"] + result["compulsory"]
            + result["implied"] + result["optional"], "incomplete structural partition")
    return dict(counts=result, width=width, catalog_sha256=digest(canonical(rows)))


def closure(rows, known, read):
    purchases, predictions = {}, {}
    unavailable, tail = set(), set()
    waves, totals = [], Counter()
    for group in ledger.space.groups(rows):
        if group.keys() <= known.keys():
            continue
        fixed = {k: known[k] for k in group if k in known}
        x = policy.prefix(group, fixed, read)
        reverse = policy.prefix(group, fixed, read, reverse=True)
        require(x.inferred == reverse.inferred and x.purchased == reverse.purchased
                and set(x.unavailable) == set(reverse.unavailable) and x.unresolved == reverse.unresolved,
                "different closure")
        purchases.update(x.purchased)
        predictions.update(x.inferred)
        unavailable.update(x.unavailable)
        tail.update(x.unresolved)
        totals.update(groups=1, stalled=bool(x.unresolved))
        for index, event in enumerate(x.rounds):
            if index == len(waves):
                waves.append(Counter())
            waves[index].update(event)
    totals.update(inferred=len(predictions), bought=len(purchases), unavailable=len(unavailable), left=len(tail))
    require(len(rows) == len(known) + sum(totals[k] for k in ("inferred", "bought", "unavailable", "left")),
            "incomplete closure")
    return purchases, predictions, unavailable, tail, dict(totals=totals, waves=waves)


def resolve(rows, known, order, read):
    scope = {k: rows[k] for k in sorted(known.keys() | set(order))}
    player = probes.State(scope)
    for k, value in known.items():
        player.observe(k, value)
    charged, failures, skipped = {}, set(), set()
    for k in order:
        player.choices(order=True)
        if k not in player.pending:
            skipped.add(k)
            continue
        value = read(k)
        if value is None:
            failures.add(k)
        else:
            player.observe(k, value)
            charged[k] = value
    kept = {k: rows[k] for k in scope if k not in failures}
    proof = probes.recover(kept, known | charged)
    return charged, failures, {k: proof[k] for k in skipped}


def hindsight(rows, known, measured, price):
    selected = known | measured
    costs = {k: 0 if k in known else price[k] for k in selected}
    bought = set()
    for group in ledger.space.groups({k: rows[k] for k in sorted(selected)}):
        truth = {k: selected[k] for k in group}
        _, optimal = ledger.certificate(group, truth, costs)
        bought.update(optimal.keys() - known.keys())
    return bought


def disposition(predicted, measured):
    check = predicted.keys() & measured.keys()
    require(all(measured[k] == predicted[k] for k in check), "forecast changed the answer")
    return dict(checked=len(check), failed_without_credit=len(predicted) - len(check),
                digest_sha256=digest(canonical(predicted)))


def evaluate(forms, parsed, registry, prior, controls, measured, price, fixed_failures):
    rows, copies = products(forms, registry.keys() | prior.keys())
    pool = normalize(rows, copies, measured)
    tests = {k: measured[k] for k in controls}
    require(all(prior[k] == measured[k] for k in prior.keys() & measured.keys()), "earlier count drift")
    known = normalize(rows, copies, prior | tests)
    buy, implied, refused, pending, report = closure(rows, known, pool.get)
    after = known | buy
    training = {k: price[k] for k in sorted(after)
                if after[k] > 0 and (k in controls or k in buy)}
    ranking, support = forecast.rankings(pending, rows, copies, parsed, after, training, registry)
    fixed = controls | (measured.keys() - rows.keys())
    required = fixed_failures + sum(price[k] for k in fixed)
    cost = sum(price[k] for k in buy)
    oracle = hindsight(rows, known, pool, price)
    require(oracle >= buy.keys(), "optimum omitted a universally required row")
    best = sum(price[k] for k in oracle)
    attempted = rows.keys() - known.keys()
    report.update(credit=disposition(implied, pool), paid_debit=cost,
                  compulsory_sha256=digest(canonical(buy)), unavailable_sha256=digest(canonical(sorted(refused))),
                  optional_sha256=digest(canonical(sorted(pending))))
    scores = {}
    for label, order in ranking.items():
        extra, failed, inferred = resolve(rows, after, order, pool.get)
        spent = cost + sum(price[k] for k in extra)
        require(len(buy) + len(extra) >= len(oracle) and spent >= best, "undercut verified optimum")
        require(pending == extra.keys() | failed | inferred.keys(), "lost optional probe")
        require(pool.keys() <= known.keys() | buy.keys() | extra.keys() | implied.keys() | inferred.keys(),
                "unverified success")
        scores[label] = dict(order_sha256=digest(canonical(order)), selected_sha256=digest(canonical(extra)),
                             inferred=disposition(inferred, pool), unavailable=len(failed),
                             total_debit=required + spent, excess=spent - best, requests=len(buy) + len(extra),
                             total_successes=len(fixed) + len(buy) + len(extra), optional_debit=spent - cost)
    require(set(controls) <= measured.keys() and len(controls) == 24, "missing controls")
    require(len(measured) == len(fixed) + len(pool.keys() - controls), "changed successful labels")
    return dict(known=len(known), available_prior=len(prior), targets=len(attempted),
                reuse=len(known.keys() & pool.keys() - controls), target_successes=len(attempted & pool.keys()),
                residual_successes=len(pending & pool.keys()), residual_zeros=sum(pool[k] == 0 for k in pending & pool.keys()),
                successes_fixed=len(fixed), required_debit=required, prefix=report, training=support,
                optimum=dict(requests=len(oracle), total_successes=len(fixed) + len(oracle),
                             total_debit=required + best, optional_debit=best - cost,
                             purchases_sha256=digest(canonical(sorted(oracle)))), methods=scores)


def panel(source):
    cases, syntax = ledger.bounds.corpus(source)
    forms = ledger.factor_forms.compile_all(cases)[0]
    observed, work, control, data = ledger.diagnostic()
    prior = ledger.projection_report.evidence()[0]["diagnostic"]
    receipt, _, _ = ledger.volume_checked.verify(ledger.volume_io.EVIDENCE)
    _, attempts = ledger.volume_comparison.collect(ledger.volume_io.EVIDENCE, receipt)
    registry = {}
    price = {}
    failures = 0
    for i, event in enumerate(attempts):
        key = event["key"]
        registry.setdefault(key, i)
        if event["status"] == "count":
            require(key not in price and event["rows"] == observed[key], "success pairing")
            price[key] = timeline.debit(event)
        else:
            failures += timeline.debit(event)
    require(registry.keys() == work.keys() and price.keys() == observed.keys()
            and sum(price.values()) + failures == data["all_debit"], "attempt coverage")
    details = {k: evaluate(forms, cases, registry, old, set(control), observed, price, failures)
               for k, old in (("controls", {}), ("prior", prior))}
    return dict(format="mandatory-probes-v1", plan=PLAN, syntax_sha256=syntax, capture=ledger.volume_checked.RECEIPT,
                syntax=structure(forms, cases, {}), after=structure(forms, cases, ledger.factor_products.measured()),
                basis=data, failures_debit=failures, scenarios=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(json.dumps(panel(parser.parse_args().source), sort_keys=True, indent=2))
