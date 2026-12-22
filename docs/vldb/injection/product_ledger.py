"""Rescore exact WDBench components under a restricted query-answer oracle."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import comb
from pathlib import Path
from random import Random

from . import bounds, factor_forms, factor_products, projection_report, product_probes as probes, product_space as space
from ..cardinality import volume_checked, volume_comparison, volume_io
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest

SEEDS = tuple(range(16))


def extract(forms, sizes):
    records, values, totals = {}, {}, Counter(observed=len(sizes))
    for k, n in sorted(sizes.items()):
        row = forms.get(k)
        if row is None:
            totals["unsupported"] += 1
        elif len(row) != 1:
            totals["sum"] += 1
        else:
            (term, weight), = row.items()
            value, remainder = divmod(n, weight)
            require(not remainder, "branch multiplicity violated")
            if not term:
                require(value == 1, "invalid observed unit")
                totals["unit"] += 1
                continue
            totals["catalog"] += 1
            totals["scaled"] += weight > 1
            totals["positive"] += value > 0
            records[k] = term
            values[k] = value
    return records, values, totals


def certificate(group, sizes, prices):
    result = probes.cheapest(group, sizes, prices)
    chosen = {k: sizes[k] for k in result.positive + result.zeros}
    require(probes.recover(group, chosen) == sizes, "certificate changed the reconstructed vector")
    return result, chosen


def describe(probes, prices):
    return dict(requests=len(probes), positive=sum(n > 0 for n in probes.values()),
                debit=sum(prices[k] for k in probes), transcript_sha256=digest(canonical(list(probes.items()))))


def measure(forms, sizes, work=None):
    records, values, totals = extract(forms, sizes)
    groups = space.groups(records)
    unit = dict.fromkeys(records, 1)
    prices = unit if work is None else {k: work[k] for k in records}
    selections = {m: {} for m in ("unit_optimal", "price_optimal", "order", "minimal", "priority")}
    sweeps = {seed: {} for seed in SEEDS}
    generators = {seed: Random(seed) for seed in SEEDS}
    signatures, activity = sha256(), Counter()
    samples = Counter()
    for group in groups:
        scope = {frozenset(x) for x in group.values()}
        expected = {k: values[k] for k in group}
        width = max(map(len, scope))
        schedule, packing, active = space.schedule(scope)
        activity["groups"] += 1
        activity["nonsingleton_groups"] += len(group) > 1
        activity["separators"] += active
        activity["separated_rows"] += active * len(group)
        activity["max_rows"] = max(activity["max_rows"], len(group))
        activity["distinct_supports"] += len(scope)
        activity["packing"] += packing
        samples.update(len(set(v)) for v in group.values())
        optimum, chosen = certificate(group, expected, unit)
        weighted, cheap = certificate(group, expected, prices)
        require(packing <= optimum.size == weighted.size, "certificate rank or support discrepancy")
        require(weighted.cost(prices) <= optimum.cost(prices), "wrongly priced optimum")
        selections["unit_optimal"].update(chosen)
        selections["price_optimal"].update(cheap)
        signatures.update(canonical([sorted(group.items()), [schedule[frozenset(row)] for row in group.values()]]))
        for name, settings in (("order", {"order": True}), ("minimal", {}), ("priority", {"priority": schedule})):
            paid = probes.run(group, expected.__getitem__, **settings)
            require(probes.recover(group, paid) == expected, "incorrect online reconstruction")
            require(len(paid) >= optimum.size, "paid below the offline rank")
            if name == "priority":
                cap = comb(width + optimum.size - 1, width) + optimum.size - 1
                require(len(paid) <= cap, "violated support bound")
            selections[name].update(paid)
        for seed, trial in sweeps.items():
            paid = probes.run(group, expected.__getitem__, generator=generators[seed])
            require(probes.recover(group, paid) == expected, "incorrect randomized reconstruction")
            trial.update(paid)
    return dict(input_sha256=digest(canonical(values)), eligible=totals, groups=activity,
                schedule_sha256=signatures.hexdigest(), width=samples, all=describe(values, prices),
                selections={label: describe(queries, prices) for label, queries in selections.items()},
                random=[describe(answers, prices) | {"seed": seed} for seed, answers in sweeps.items()])


def conditional(forms, earlier, controls, completed, work):
    """Post hoc whole-label debit. A previously known label can also be a terminal failure."""
    all_rows, values, _ = extract(forms, earlier | completed)
    certified = set(all_rows) & earlier.keys()
    targets = set(all_rows) - certified
    fixed = (work.keys() - set(all_rows)) | set(controls)
    require(targets.isdisjoint(fixed) and all(k in earlier for k in controls), "lost calibration")
    labels = ("unit_optimal", "price_optimal", "order", "minimal", "priority")
    choices = {name: {} for name in labels}
    unit = {k: int(k in targets) for k in all_rows}
    prices = {k: work[k] if k in targets else 0 for k in all_rows}
    for group in space.groups(all_rows):
        if targets.isdisjoint(group):
            continue
        known = {k: values[k] for k in group if k in certified}
        expected = {k: values[k] for k in group}
        tiers = space.schedule({frozenset(t) for t in group.values()})[0]
        for label, weights in zip(labels[:2], (unit, prices), strict=True):
            _, paid = certificate(group, expected, weights)
            choices[label].update({k: v for k, v in paid.items() if k not in known})
        for label in labels[2:]:
            config = {"order": label == "order", "priority": tiers if label == "priority" else None}
            charged = probes.run(group, expected.__getitem__, initial=known, **config)
            require(probes.recover(group, known | charged) == expected, "conditional reconstruction error")
            choices[label].update(charged)
    committed = sum(work[k] for k in fixed)
    methods = {}
    for label, paid in choices.items():
        require(paid.keys() <= targets, "charged knowledge")
        row = describe(paid, prices)
        methods[label] = row | dict(total_debit=row["debit"] + committed)
    return dict(earlier=len(earlier), known_inputs=len(certified), attempted=describe(
                {k: values[k] for k in sorted(targets)}, prices), controls=len(controls),
                preserved=len(fixed), mandatory_debit=committed, all_original=sum(work.values()),
                reused_prior=len(work) - len(targets) - len(fixed), stages=methods)


def diagnostic():
    record, _, stages = volume_checked.verify(volume_io.EVIDENCE)
    observed = {k: n for group in stages.values() for k, (_, n) in group.items()}
    _, attempts = volume_comparison.collect(volume_io.EVIDENCE, record)
    work = Counter()
    statuses = Counter()
    for entry in attempts:
        statuses[entry["status"]] += 1
        metrics = entry["metrics"]
        work[entry["key"]] += 1 + metrics["visits"] + metrics["searches"]
    require(set(record["roster"]) == work.keys(), "lost diagnostic questions")
    return observed, work, record["controls"], dict(assigned=len(work), attempts=len(attempts), statuses=statuses,
                                all_debit=sum(work.values()), completed_debit=sum(work[k] for k in observed))


def panel(source):
    cases, syntax = bounds.corpus(source)
    raw, _ = factor_forms.compile_all(cases, simplify=False)
    simplified, _ = factor_forms.compile_all(cases)
    measured = factor_products.measured()
    small, work, controls, ledger = diagnostic()
    earlier = projection_report.evidence()[0]["diagnostic"]
    return dict(format="wd-product-probe-scores-v1", syntax_sha256=syntax,
                measured_sha256=digest(canonical(measured)), heap_diagnostic=volume_checked.RECEIPT,
                conditional=conditional(simplified, earlier, controls, small, work),
                diagnostic_ledger=ledger, all_raw=measure(raw, measured),
                all_simplified=measure(simplified, measured), diagnostic_selected=measure(simplified, small, work))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    print(json.dumps(panel(cli.parse_args().source), sort_keys=True, indent=2))
