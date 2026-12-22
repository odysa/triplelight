"""Compare frozen path predictions and intervals with accepted numerical measurements."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import bounds, projection_report
from ..cardinality import report, volume_acquire, volume_checked, volume_comparison, volume_io, volume_plan
from ..cardinality.capture import canonical
from audit_pack import parse, require, same
from prepare import digest

EVIDENCE = volume_io.EVIDENCE.parent / "wd-path-projections"


def frozen(source):
    # Rebuild the last source pool without using any of the path measurements.
    data = parse((EVIDENCE / "frozen.json").read_bytes())
    require(not projection_report.blocked(data), "changed projection study")
    corpus, shape = bounds.corpus(source)
    record = volume_acquire.registration()
    known, threshold, refs, admission = projection_report.evidence()
    require(shape == data["syntax_sha256"] and same(refs, data["references"])
            and admission == data["direct_calibration_sha256"] and volume_acquire.PIN == data["roster"],
            "projection inputs changed")
    stage, closed, intervals = projection_report.evaluate(corpus, record, known["diagnostic"], threshold)
    require(same(stage, data["stages"]["diagnostic"]) and digest(canonical(closed)) == data["prediction_sha256"],
            "frozen projections disagree")
    return intervals, closed


def summarize(keys, intervals, predictions, measured, historical, statuses):
    totals = Counter(assigned=len(keys))
    gaps, methods = Counter(), Counter()
    disputes, added = {}, {}
    for key in keys:
        lo, ordinary, hi = intervals[key]
        prediction = predictions.get(key)
        require(type(lo) is int and lo >= 0 and (ordinary is None) == (hi is None), "invalid interval")
        if hi is not None:
            require(type(ordinary) is int and type(hi) is int and lo <= hi <= ordinary, "inconsistent ceilings")
        require((prediction is not None) == (lo == hi) and
                (prediction is None or (type(prediction) is int and prediction == lo)), "different projection class")
        if hi is not None:
            totals["finite"] += 1
            totals["stricter"] += hi < ordinary
        if prediction is not None:
            totals["equality"] += 1
        if key not in measured:
            if prediction is not None:
                gaps.update(statuses[key])
                if key not in historical:
                    added[key] = prediction
            continue
        method, value = measured[key]
        totals["measured"] += 1
        totals["nonzero_floor_tested"] += lo > 0
        totals["finite_tested"] += hi is not None
        totals["stricter_tested"] += hi is not None and hi < ordinary
        totals["strictly_between"] += hi is not None and lo < value < hi
        totals["unknown_upper_tested"] += hi is None
        if lo > value or (hi is not None and hi < value):
            disputes[key] = dict(lower=lo, upper=hi, actual=value, method=method)
        if prediction is None:
            totals["one_sided_lower_tight"] += value == lo
            totals["one_sided_upper_tight"] += value == hi
        else:
            methods[method] += 1
            totals["equality_tested"] += 1
            totals["previously_unmeasured_tested"] += key not in historical
            totals["prediction_agreement"] += value == prediction
            totals["positive_prediction_agreement"] += value == prediction and value > 0
    return dict(cases=totals, sources=methods, untested_equality_attempts=gaps, conflicts=disputes,
                extra_sizes=len(added), extra_above_cap=sum(n > report.LIMITS["max_rows"] for n in added.values()),
                extra_rows=sum(added.values()), extra_sha256=digest(canonical(added)))


def compare(source, folder=volume_io.EVIDENCE):
    intervals, predicted = frozen(source)
    record, comparison, groups = volume_checked.verify(folder)
    stages = volume_checked.STAGES
    answers = {k: v for phase in stages for k, v in groups[phase].items()}
    raw = volume_comparison.collect(folder, record)[1]
    statuses = {k: [] for k in record["roster"]}
    for r in raw:
        statuses[r["key"]].append(r["phase"] + "_" + r["status"])
    _, historical, threshold, _ = report.anchors()
    summaries = {name: summarize(record[name], intervals, predicted, answers, historical, statuses)
                 for name in projection_report.COHORTS}
    contradictions = any(item["conflicts"] for item in summaries.values())
    require(sum(v["cases"]["assigned"] for v in summaries.values()) == len(intervals)
            and sum(v["cases"]["measured"] for v in summaries.values()) == len(answers)
            and sum(v["cases"]["equality"] for v in summaries.values()) == len(predicted), "omitted assignments")
    packet = volume_plan.prior()[0]
    extra = {k: n for k, n in predicted.items() if k not in answers and k not in historical}
    ledger = report.score(packet, {k: ("projected", n) for k, n in predicted.items()})
    agreement = not report.errors(ledger)
    data = dict(format="wd-projection-check-v1", prior_projection=projection_report.RECEIPT,
                admissions=volume_checked.RECEIPT, measured_sha256=digest(canonical(comparison)),
                summaries=summaries, intervals_consistent=not contradictions, original_agreement=agreement,
                historical_sha256=digest(canonical(ledger)), additions=len(extra),
                additions_sha256=digest(canonical(extra)), additional_threshold_overlaps=len(extra.keys() & threshold),
                additions_by_family=Counter(k.split("/")[0] for k in extra))
    return data, extra


def counts(source, folder=volume_io.EVIDENCE):
    data, added = compare(source, folder)
    require(data["intervals_consistent"] and data["original_agreement"], "prediction disagreement")
    return added


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--folder", type=Path, default=volume_io.EVIDENCE)
    args = cli.parse_args()
    body, _ = compare(args.source, args.folder)
    print(json.dumps(body, sort_keys=True, indent=2))
    raise SystemExit(int(not (body["intervals_consistent"] and body["original_agreement"])))
