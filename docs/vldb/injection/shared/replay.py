"""Score once-per-factor exposure and the original scalar debit on identical requests."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from . import core
from .. import product_prefix_replay as scores
from ..factor_span import require
from ...cardinality.capture import canonical
from prepare import digest

PIN = "f116a00f5d08e72bc79a233d8d693636af55ff26"
ledger = scores.ledger
probes = scores.probes


def trim(group, known, order, expected):
    paid, failures, _ = scores.resolve(group, known, order, expected.__getitem__)
    require(not failures, "unavailable terminal in a successful-only panel")
    return paid


def options(group, known, expected, prices):
    """The closure's order is recorded at purchase time. Paid full answers suffice for later trimming."""
    targets = sorted(group.keys() - known.keys())
    _, optimum = ledger.certificate(group, expected, prices)
    stable = trim(group, known, targets, expected)
    ordered = []

    def acquire(k):
        ordered.append(k)
        return expected[k]

    prefix = core.close(group, known, acquire)
    require(set(ordered) == set(prefix.paid), "inconsistent purchase order")
    tail = trim(group, known | prefix.paid, prefix.open, expected)
    minimal = trim(group, known, [*ordered, *prefix.open], expected)
    return dict(all={k: expected[k] for k in targets},
                optimum={k: n for k, n in optimum.items() if k not in known},
                stable=stable, closure=prefix.paid | tail, trimmed=minimal), prefix

def score(forms, target, prior, price, costs):
    group_rows, copies = scores.products(forms, prior.keys() | target.keys())
    require(all(prior[k] == target[k] for k in prior.keys() & target.keys()), "inconsistent prior")
    prior_values = scores.normalize(group_rows, copies, prior)
    truth = scores.normalize(group_rows, copies, prior | target)
    totals = Counter(variables=len(core.factors(group_rows.values())),
                     known=len(prior_values), targets=len(truth) - len(prior_values))
    waves, methods, proof = [], {}, sha256()
    chosen, refusals = {}, []
    for group in ledger.space.groups(group_rows):
        if group.keys() <= prior_values.keys():
            continue
        known = {k: prior_values[k] for k in group if k in prior_values}
        expected = {k: truth[k] for k in group}
        prices = {k: 0 if k in known else price[k] for k in group}
        try:
            outcomes, prefix = options(group, known, expected, prices)
        except ValueError as error:
            if str(error) != "activation budget":
                raise
            refusals.append(dict(labels=len(group), signature=digest(canonical(sorted(group)))))
            continue
        shape = core.Shapes(group, known)
        active = core.factors(group[k] for k, v in expected.items() if v)
        needed = core.needed(shape.all, active) - shape.exposed
        acquired = prefix.exposed - shape.exposed
        require(acquired <= needed and (prefix.open or acquired == needed), "mandatory charge")
        totals.update(groups=1, solved=not prefix.open, skipped=len(prefix.skipped), pending=len(prefix.open),
                      moves=len(prefix.paid), optimum=len(needed), activated=len(acquired),
                      states=prefix.states, lookup=len(shape.universe - shape.exposed))

        for i, (probes_count, factors) in enumerate(prefix.waves):
            if i == len(waves):
                waves.append(Counter())
            waves[i].update(groups=1, probes=probes_count, factors=factors)
        for policy, charges in outcomes.items():
            require(probes.recover(group, known | charges) == expected, "answer disagreement")
            exposed = core.factors(group[k] for k in charges) - shape.exposed
            require(exposed >= needed, "cheaper than offline factor optimum")
            if policy == "optimum":
                require(exposed == needed, "nonminimal certificate exposure")
            methods.setdefault(policy, Counter()).update(
                probes=len(charges), touched=len(exposed),
                extras=len(exposed - needed), debit=sum(prices[k] for k in charges))
            chosen.setdefault(policy, []).extend(sorted(charges))
        proof.update(canonical([group, prefix.waves, prefix.open, sorted(acquired), sorted(needed)]))
    for policy, labels in chosen.items():
        methods[policy].update(total_scalar=methods[policy]["debit"] + costs)
    if not refusals:
        require(totals["targets"] == methods["all"]["probes"] and
                totals["lookup"] == methods["all"]["touched"], "coverage")
    return dict(totals=totals, fixed_scalar=costs, waves=waves, methods=methods, refusals=refusals,
                closure_sha256=proof.hexdigest(), selected={k: digest(canonical(v)) for k, v in chosen.items()})

def panel(source):
    corpus, syntax = ledger.bounds.corpus(source)
    forms = ledger.factor_forms.compile_all(corpus)[0]
    observed = ledger.factor_products.measured()
    all_answers = score(forms, observed, {}, dict.fromkeys(observed, 1), 0)
    terminal, _, controls, data = ledger.diagnostic()
    prior = ledger.projection_report.evidence()[0]["diagnostic"]
    paid = {k: terminal[k] for k in controls}
    receipt, _, _ = ledger.volume_checked.verify(ledger.volume_io.EVIDENCE)
    _, attempts = ledger.volume_comparison.collect(ledger.volume_io.EVIDENCE, receipt)
    fee = {r["key"]: scores.timeline.debit(r) for r in attempts if r["status"] == "count"}
    fixed = terminal.keys() - scores.products(forms, terminal)[0].keys() | paid.keys()
    lost = sum(scores.timeline.debit(r) for r in attempts if r["status"] != "count")
    require(fee.keys() == terminal.keys() and sum(fee.values()) + lost == data["all_debit"], "missing attempts")
    expense = sum(fee[k] for k in fixed) + lost
    decision = {name: score(forms, terminal, free | paid, fee, expense)
                for name, free in (("controls", {}), ("earlier", prior))}
    return dict(format="shared-purchases-v1", plan=PIN, syntax_sha256=syntax, measured=len(observed),
                all_answers=all_answers, historical=data, selected_successes=len(terminal), fixed=len(fixed),
                unavailable_debit=lost, receipt=ledger.volume_checked.RECEIPT, prices=decision)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    print(json.dumps(panel(cli.parse_args().source), sort_keys=True, indent=2))
