"""Compare isolated count-only measurements with the original direct evidence."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import calibration, capture, java, pair_plan, pair_trial, pair_wire, plan, report
from audit_pack import LIMITS, parse, require, same
from prepare import digest


def observations():
    packet = capture.load(capture.OUT / "observations.json.gz")
    require(digest(capture.canonical(packet)) == plan.CAPTURE, "changed historical native observations")
    historical = {}
    for key in pair_plan.CASES:
        i = capture.ORDER.index(key)
        cells = Counter()
        for job in packet["jobs"].values():
            status, rows, _, _ = packet["profiles"][job["profile"]][i]
            cells[job["mode"], status, rows] += 1
        historical[key] = [dict(mode=mode, status=status, rows=rows, runs=n)
                           for (mode, status, rows), n in sorted(cells.items())]
    return historical


def compare(answers, prior, earlier, thresholds):
    loop, square, single, compound = pair_plan.CASES
    fresh = {loop: answers["diagonal"]["rows"], square: answers["primary"]["rows"],
             single: answers["later"][0]["rows"], compound: answers["later"][1]["rows"]}
    alternative = answers["partition_sum"]
    if alternative is not None:
        require(fresh[square] is None, "unexpected supplementary order after complete first pass")
    issues = []
    for key, size in fresh.items():
        if size is None and key == square:
            size = alternative
        if size is None:
            continue
        if key in earlier and size != earlier[key]:
            issues.append(dict(key=key, method="prior_exact", observed=size, prior=earlier[key]))
        if key in thresholds and size <= LIMITS["max_rows"]:
            issues.append(dict(key=key, method="prior_threshold", observed=size, minimum=LIMITS["max_rows"] + 1))
        for sample in prior[key]:
            if sample["rows"] is not None and size != sample["rows"]:
                issues.append(dict(key=key, method="native_observation", observed=size, prior=sample))
    return dict(formulas={k: fresh[k] for k in (loop, square)}, later={k: fresh[k] for k in (single, compound)},
                partition_only=alternative, disagreements=issues)


def inspect(directory):
    record = pair_trial.registration()
    receipt = parse((directory / "capture.json").read_bytes())
    raw = (directory / "frequency.out").read_bytes()
    require(same(receipt, dict(plan=pair_trial.PLAN, fixture=pair_trial.TINY, stream_sha256=digest(raw))),
            "wrong receipt or transcript")
    answers = pair_wire.decode(raw)
    prior = observations()
    exact = calibration.counts(java.EVIDENCE, include_diagnostic=True)
    thresholds = report.anchors()[2]
    require(exact.keys() & pair_plan.CASES.keys() == {record["primary"][0]}
            and set(thresholds) & pair_plan.CASES.keys() == set(record["later"]), "changed anchor scope")
    earlier = {key: exact[key] for key in pair_plan.CASES if key in exact}
    checked = compare(answers, prior, earlier, thresholds)
    return dict(format="wd-squared-frequency-audit-v1", receipt=receipt, prior_exact=earlier,
                prior_above=record["later"], historical_native=prior, answers=answers, **checked)


def counts(directory, *, include_partitions=False, include_later=False):
    """Exclude any fallback and later control unless the caller explicitly requests those readings."""
    require(type(include_partitions) is bool and type(include_later) is bool, "ambiguous scope")
    result = inspect(directory)
    require(not result["disagreements"], "unresolved measurement disagreement")
    values = {k: n for k, n in result["formulas"].items() if n is not None}
    if include_partitions and result["partition_only"] is not None:
        values[list(pair_plan.CASES)[1]] = result["partition_only"]
    if include_later:
        values.update(result["later"])
    return values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(inspect(parser.parse_args().directory), sort_keys=True, indent=2))
