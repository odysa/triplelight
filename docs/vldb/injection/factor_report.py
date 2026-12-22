"""Post hoc algebraic checks on the frozen WDBench queries and independent lengths."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import bounds, factor_counts, factor_forms, factor_products, projection_comparison, projection_report
from ..cardinality import report, volume_acquire, volume_checked, volume_io, volume_plan
from ..cardinality.capture import canonical
from audit_pack import require, uint
from prepare import digest

METHODS = ("products", "linear", "simplified")


def code(forms, shapes):
    rows = [(key, sorted(row.items())) for key, row in forms.items()]
    return dict(form_sha256=digest(canonical([shapes, rows])), components=len(shapes),
                supported=len(rows), available=Counter(k.split("/")[0] for k, _ in rows),
                multi_term=sum(len(row) > 1 for _, row in rows),
                multi_factor=sum(any(len(t) > 1 for t, _ in row) for _, row in rows))


def extend(pool, additional):
    result = dict(pool)
    for k, n in additional.items():
        require(result.setdefault(k, n) == n, "inconsistent references")
    return result


def describe(answers):
    return dict(proved=len(answers), rows=sum(answers.values()), positive=sum(bool(n) for n in answers.values()),
                above_cap=sum(n > bounds.CAP for n in answers.values()),
                by_family=Counter(k.split("/")[0] for k in answers), sizes_sha256=digest(canonical(answers)))


def evaluate(forms, sources, *, sums):
    given = {k: sources[k] for k in forms.keys() & sources.keys()}
    answers, fixed, trace = factor_counts.Equations(forms, given).infer(sums=sums)
    extra = {k: n for k, n in answers.items() if k not in given}
    info = dict(inputs=len(given), inputs_sha256=digest(canonical(given)), rounds=trace,
                fixed_sha256=digest(canonical(sorted(fixed.items()))), extra=describe(extra))
    return info, extra


def scope(keys, predictions, measured, ceilings):
    sizes = {k: predictions[k] for k in keys if k in predictions}
    checked = {k: n for k, n in sizes.items() if k in measured}
    added = {k: n for k, n in sizes.items() if k not in measured}
    require(not any(n <= bounds.CAP for k, n in sizes.items() if k in ceilings), "threshold contradiction")
    conflicts = {k: [n, measured[k]] for k, n in checked.items() if n != measured[k]}
    return dict(attempts=len(keys), predicted=describe(sizes), tested=describe(checked), extra=describe(added),
                disagreements=conflicts)


def cases(exact, observations, projection):
    pools = {"earlier": exact}
    merged = exact
    for stage, entries in observations.items():
        merged = extend(merged, {k: n for k, (_, n) in entries.items()})
        pools[stage] = merged
    pools["with_projections"] = extend(merged, projection)
    return pools, merged


def run(source):
    corpus, syntax = bounds.corpus(source)
    form = {option: factor_forms.compile_all(corpus, simplify=option) for option in (False, True)}
    require(form[True][0].keys() == form[False][0].keys(), "simplification changed coverage")
    stages, thresholds, refs, direct = projection_report.evidence()
    _, projected = projection_comparison.frozen(source)
    registration, _, observations = volume_checked.verify(volume_io.EVIDENCE)
    pools, measured = cases(stages["diagnostic"], observations, projected)
    cohorts = {k: registration[k] for k in projection_report.COHORTS}
    cohorts["all"] = list(corpus)
    result = dict(format="wd-factor-equations-v1", syntax_sha256=syntax, historical=refs,
                  calibration=direct, path_capture=volume_checked.RECEIPT,
                  registration=volume_acquire.PIN, equality=projection_report.PREDICTION,
                  raw=code(*form[False]), simplified=code(*form[True]), stages={})
    conflicts, proved = {}, {}
    for stage, pool in pools.items():
        info, union = {}, {}
        for method in METHODS:
            item, extra = evaluate(form[method == "simplified"][0], pool, sums=method != "products")
            item["additional"] = len(extra.keys() - union.keys())
            item["absent_in_method"] = len(union.keys() - extra.keys())
            union = extend(union, extra)
            info[method] = item
        tests = {name: scope(assignments, union, measured, thresholds) for name, assignments in cohorts.items()}
        conflicts.update(tests["all"]["disagreements"])
        result["stages"][stage] = dict(sources=len(pool), methods=info, union=tests)
        proved = extend(proved, union)
    added = {k: n for k, n in proved.items() if k not in pools["with_projections"]}
    products, receipts = factor_products.prove(form[False][0], measured)
    require(factor_products.separate(products, projected) == added, "different shorter product proof")
    result.update(products=receipts, confirmed_previous=len(products.keys() & projected.keys()),
                  earlier_threshold_overlap=len(thresholds & added.keys()))
    packet = volume_plan.prior()[0]
    wide = {k for k in added if not uint(added[k])}
    comparable = {k: ("algebraic", n) for k, n in added.items() if k not in wide}
    ledger = report.score(packet, comparable)
    result.update(conflicts=conflicts, extra=describe(added), original_agreement=not report.errors(ledger),
                  wider_without_observations=volume_checked.wide_check(packet, wide),
                  comparison_sha256=digest(canonical(ledger)))
    return result, added


def blocked(data):
    return bool(data["conflicts"] or not data["original_agreement"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    args = cli.parse_args()
    body, _ = run(args.source)
    print(json.dumps(body, sort_keys=True, indent=2))
    raise SystemExit(int(blocked(body)))
