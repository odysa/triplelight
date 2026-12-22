"""Bound the frozen path panel using neither its HDT path answers nor any engine result lengths."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from . import bounds, transfer, upper
from ..cardinality import acquire, calibration, java, report, volume_acquire
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest

PREDICTION = "9c25d2ef41ec8a39ffb88458dedc63f37628646414c775b21556195cceffbdfd"
RECEIPT = "e5217dca6cffcc8145f18430b657c79702e2d933feeb156d7232d2f7e5689ab8"
COHORTS = ("controls", "focus", "secondary")


def evidence():
    _, sizes, lower, pins = report.anchors()
    pool = {k: n for k, (_, n) in sizes.items()}
    review, first, diagnostic = calibration.verify(java.EVIDENCE)
    require(not calibration.blocked(review), "unverified direct panel")
    stages = {"historical": dict(pool)}
    for label, counts in (("calibrated", first), ("diagnostic", diagnostic)):
        for k, n in counts.items():
            require(pool.setdefault(k, n) == n, "conflicting exact inputs")
            require(k not in lower or n > bounds.CAP, "conflicting threshold")
        stages[label] = dict(pool)
    return stages, lower, pins, digest(canonical(review))


def certificate(items):
    if items is None:
        return None
    limits, covers = items

    def one(cover):
        return [cover.degree, cover.size,
                [[p.source, p.arm, [[x.hex(), y.hex()] for x, y in p.terms]] for p in cover.witnesses]]

    return [limits, [[one(c) for c in pair] for pair in covers]]


def summarize(keys, intervals, exact):
    closed = {k: intervals[k][0] for k in keys if intervals[k][0] == intervals[k][2]}
    fresh = {k: n for k, n in closed.items() if k not in exact}
    finite = {k: intervals[k] for k in keys if intervals[k][2] is not None}
    integral = {k for k, (lo, hi, _) in finite.items() if lo == hi}
    better = [k for k, (_, a, b) in finite.items() if b < a]
    return dict(assigned=len(keys), finite=len(finite), positive=sum(intervals[k][0] > 0 for k in keys),
                half_integral_tighter=len(better), ordinary_exact=len(integral), exact=len(closed),
                empty=sum(n == 0 for n in closed.values()), above_cap=sum(n > bounds.CAP for n in closed.values()),
                new=len(fresh), new_rows=sum(fresh.values()), new_family=Counter(k.split("/")[0] for k in fresh),
                new_sha256=digest(canonical(fresh)), closed_sha256=digest(canonical(closed)))


def evaluate(corpus, record, exact, thresholds):
    numbers = dict(exact)
    for key in thresholds:
        require(key not in exact or exact[key] > bounds.CAP, "contradictory anchor")
        numbers.setdefault(key, bounds.CAP + 1)
    lower = transfer.Index(corpus, numbers, acquire.registration()["graph"])
    ceiling = upper.Index(corpus, exact)
    material = sha256()
    intervals, errors = {}, {}
    for key in record["roster"]:
        branches = corpus[key]
        witness = lower.derive(key, branches)["combined"]
        limits = ceiling.solve(key, branches)
        material.update(canonical([key, bounds.trace(witness), certificate(limits)]))
        low = witness.lower
        single, double = (None, None) if limits is None else limits[0]
        intervals[key] = (low, single, double)
        if (double is not None and max(low, numbers.get(key, 0)) > double) or (key in exact and low > exact[key]):
            errors[key] = [low, double, numbers.get(key)]
    closed = {k: x for k, (x, _, y) in intervals.items() if x == y}
    means = {name: summarize(record[name], intervals, exact) for name in COHORTS}
    row = dict(sources=len(exact), inputs_sha256=digest(canonical(exact)), certificate_sha256=material.hexdigest(),
               intervals_sha256=digest(canonical(intervals)), contradictions=errors, summary=means,
               closed_sha256=digest(canonical(closed)), new=sum(v["new"] for v in means.values()))
    return row, closed, intervals


def zero_only(corpus, known):
    """Use only the initial empty results. A single failed mandatory atom is enough."""
    index = upper.Index(corpus, {k: n for k, n in known.items() if n == 0})
    empty = []
    for key, branches in corpus.items():
        tests = [upper.mandatory(branch) for branch in branches]
        if all(upper.eligible(branch) and index.offers(key, branch) for branch in tests):
            empty.append(key)
    return dict(assigned=len(corpus), inputs=len(index.sizes), proved=len(empty),
                new=sum(k not in known for k in empty), assignment_sha256=digest(canonical(empty)),
                conflicts=[k for k in empty if known.get(k, 0) != 0])


def run(source):
    corpus, shape = bounds.corpus(source)
    record = volume_acquire.registration()
    require(record["roster"] == sum((record[k] for k in COHORTS), []), "unexpected panel")
    stages, thresholds, pins, direct = evidence()
    work, closed, last = {}, {}, {}
    for stage, exact in stages.items():
        result, answers, intervals = evaluate(corpus, record, exact, thresholds)
        for k, (old, _, prev) in last.items():
            low, _, high = intervals[k]
            require(low >= old and (prev is None or (high is not None and high <= prev)), "nonmonotone interval")
        require(all(answers.get(k) == n for k, n in closed.items()), "changed earlier prediction")
        work[stage], closed, last = result, answers, intervals
    data = dict(format="wd-path-projections-v1", syntax_sha256=shape, references=pins,
                zero_only=zero_only(corpus, stages["historical"]),
                direct_calibration_sha256=direct, roster=volume_acquire.PIN, stages=work,
                assigned=len(record["roster"]), prediction_sha256=digest(canonical(closed)))
    return data, closed


def blocked(data):
    return bool(data["prediction_sha256"] != PREDICTION or digest(canonical(data)) != RECEIPT
                or data["zero_only"]["conflicts"]
                or any(x["contradictions"] for x in data["stages"].values()))


def counts(source):
    """Return assignment-level cardinalities only after reproducing the frozen commitments."""
    data, closed = run(source)
    require(not blocked(data), "conflicting or changed projection ledger")
    return closed


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    args = cli.parse_args()
    receipt, _ = run(args.source)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    raise SystemExit(int(blocked(receipt)))
