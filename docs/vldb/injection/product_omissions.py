"""Extra conditional tests and a no-credit cross-check on inferred failed labels."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import product_mandatory_check as finite, product_prefix_replay as scores, projection_comparison
from .factor_span import require
from ..cardinality.capture import canonical
from prepare import digest


def contradictory():
    variants = [[(1, 1, 1), (-1, -1, -1)],
                [(1, 1, 1), (-1, 2, 2), (-2, -2, -2)],
                [(1, 1, 1), (-1, 2, 2), (-2, 3, 3), (-3, -3, -3)],
                [(i, j, i) for i in (1, -1) for j in (2, -2)]]
    evidence = []
    for formula in variants:
        for clauses in (formula, list(reversed(formula))):
            result = finite.boolean_check(clauses)
            require(not result["satisfiable"], "expected contradiction")
            evidence.append(result)
    return evidence


def corroborate(keys, copies, predictions, later):
    extra = {}
    for k in predictions.keys() - keys:
        size = predictions[k] * copies[k]
        methods = [name for name, data in later.items() if k in data]
        require(all(later[name][k] == size for name in methods), "later arithmetic contradiction")
        extra[k] = (size, methods[0] if methods else "unchecked")
    return dict(counts=Counter(source for _, source in extra.values()), sha256=digest(canonical(extra)))


def replay(source):
    ledger = scores.ledger
    parsed = ledger.bounds.corpus(source)[0]
    forms = ledger.factor_forms.compile_all(parsed)[0]
    observed, _, controls, _ = ledger.diagnostic()
    receipt, _, _ = ledger.volume_checked.verify(ledger.volume_io.EVIDENCE)
    _, attempts = ledger.volume_comparison.collect(ledger.volume_io.EVIDENCE, receipt)
    first, price = {}, {}
    for i, event in enumerate(attempts):
        key = event["key"]
        first.setdefault(key, i)
        if event["status"] == "count":
            price[key] = scores.timeline.debit(event)
    old = ledger.projection_report.evidence()[0]["diagnostic"]
    receipts = ledger.factor_products.measured()
    later = dict(projection=projection_comparison.counts(source), algebra=ledger.factor_products.counts(source))
    canonical_results = scores.panel(source)
    trials = {}
    for name, prior in (("controls", {}), ("prior", old)):
        rows, copies = scores.products(forms, first.keys() | prior.keys())
        pool = scores.normalize(rows, copies, observed)
        known = scores.normalize(rows, copies, prior | {k: observed[k] for k in controls})
        bought, guessed, _, pending, _ = scores.closure(rows, known, pool.get)
        disclosed = known | bought
        train = {k: price[k] for k in disclosed if disclosed[k] and (k in controls or k in bought)}
        orders, _ = scores.forecast.rankings(pending, rows, copies, parsed, disclosed, train, first)
        expected = canonical_results["scenarios"][name]
        require(expected["prefix"]["credit"] == scores.disposition(guessed, pool), "prefix predictions changed")
        item = dict(initial=corroborate(pool.keys(), copies, guessed, later))
        for rule, order in orders.items():
            _, _, inferred = scores.resolve(rows, disclosed, order, pool.get)
            require(expected["methods"][rule]["inferred"] == scores.disposition(inferred, pool),
                    "residual predictions changed")
            item[rule] = corroborate(pool.keys(), copies, inferred, later)
        trials[name] = item
    rows, copies = scores.products(forms, parsed)
    known = scores.normalize(rows, copies, receipts)
    implied = {}
    for group in ledger.space.groups(rows):
        if group.keys() <= known.keys():
            continue
        values = {k: known[k] for k in group if k in known}
        targets = scores.logic.classify(group, values).implied
        chosen = {k: rows[k] for k in sorted(values.keys() | targets)}
        derived = scores.probes.recover(chosen, values)
        implied.update({k: derived[k] for k in targets})
    return dict(format="mandatory-crosscheck-v1", scores_sha256=digest(canonical(canonical_results)),
                later=trials, full=corroborate(known.keys(), copies, implied, later),
                contradictions=contradictory())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(json.dumps(replay(parser.parse_args().source), sort_keys=True, indent=2))
