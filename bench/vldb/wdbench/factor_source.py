"""Pair OPTIONAL consumers at identical root policies and audit all earlier byte comparisons."""

import argparse
from collections import Counter
import json
from pathlib import Path

from factor_compressed_cases import ARMS, ORDERS, POLICIES, WITH_DIRECT
from factor_compressed_report import METRICS
from factor_race import REQUESTS
from factor_race_report import paired
from factor_scope import digest, require
from run import unique_object

OLD = Path(__file__).resolve().parents[2] / "results/optional-compressed/report.json"
OLD_SHA = "9df83e959c7ab23174720ead37a671db0e51cadd593cb7a63e0569958880b0f3"
COUNTERS = ("probes", "index_bytes", "index_reads", "dictionary_bytes")


def values(sample, arms, metric):
    return dict(zip(arms, sample[metric], strict=True))


def sign(delta):
    return "more" if delta > 0 else "fewer" if delta < 0 else "equal"


def prior(old, current, phase):
    """Keep the signed before/after contingency table, even when both totals are zero."""
    previous, repeats = Counter(), {name: Counter() for name in COUNTERS}
    require(set(old) == set(current))
    for name, case in old.items():
        fresh = current[name]
        require(case["reference"] == fresh["reference"] and case["eligible"] == fresh["eligible"])
        for metric in COUNTERS:
            a, b = values(case[phase], ARMS, metric), values(fresh[phase], WITH_DIRECT, metric)
            repeats[metric].update(sign(b[arm] - a[arm]) for arm in ARMS)
            if metric == "index_bytes" and case["eligible"]:
                for mode in ORDERS:
                    scalar, packed = f"{mode}/scalar", f"{mode}/packed"
                    before = sign(a[packed] - a[scalar])
                    after = sign(b[packed] - b[scalar])
                    previous[f"{before}_to_{after}"] += 1
    return dict(all_repeated=repeats, eligible_packed_vs_scalar=previous)


def by_consumer(cases, phase):
    """Use lower medians for each phase, including negative and tied cases."""
    records = [c[phase] for c in cases.values() if c["eligible"]]
    work = {}
    for metric in ("probes", *METRICS):
        rows = [values(record, WITH_DIRECT, metric) for record in records]
        pairs = {}
        for mode in ORDERS:
            for policy in POLICIES:
                candidate, baseline = f"{mode}/{policy}", f"direct/{policy}"
                pair = paired(rows, candidate, baseline)
                difference = sum(r[candidate] - r[baseline] for r in rows)
                pairs[candidate] = dict(pair, difference=difference)
        work[metric] = pairs
    invariants = Counter()
    for row in records:
        calls = values(row, WITH_DIRECT, "probes")
        suffix = row["logical"]["suffix"]
        for mode in ORDERS:
            delta = suffix[mode] - suffix["direct"]
            require(all(calls[f"{mode}/{policy}"] - calls[f"direct/{policy}"] == delta
                        for policy in POLICIES))
            invariants[mode] += 1
    return dict(eligible=len(records), conserved=invariants, versus_direct=work)


def compare(current, old=OLD):
    first, second = old.read_bytes(), current.read_bytes()
    require(digest(first) == OLD_SHA)
    previous, fresh = (json.loads(data, object_pairs_hook=unique_object) for data in (first, second))
    require(previous["order"] == list(ARMS) and fresh["order"] == list(WITH_DIRECT))
    require(set(previous["panels"]) == set(fresh["panels"]))
    result = dict(previous=digest(first), current=digest(second), panels={})
    for size, panel in fresh["panels"].items():
        older = previous["panels"][size]
        require(older["inputs"] == panel["inputs"])
        if panel.get("incomplete"):
            result["panels"][size] = dict(incomplete=True)
            continue
        result["panels"][size] = {
            phase: dict(by_consumer(panel["cases"], phase),
                        prior=prior(older["cases"], panel["cases"], phase))
            for phase in REQUESTS}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as out:
        json.dump(compare(args.report), out, sort_keys=True, indent=2)
        out.write("\n")
