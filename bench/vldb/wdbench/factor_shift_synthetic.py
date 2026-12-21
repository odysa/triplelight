"""Exploratory failure control for the additive identity on older generated summaries."""

import argparse
from collections import Counter
from pathlib import Path

from factor_compressed_cases import WITH_DEFER
from factor_compressed_receipts import read
from factor_diagnostic import write
from factor_race import REQUESTS
from factor_scope import digest, require
from factor_shift import BASELINE, TESTS
from factor_source import COUNTERS, values


SHA = "be1450895534e866a27d6f33f25852db6d56afea9a8145a584071be35c260cfb"
FIELDS = (*COUNTERS, "cpu_ns")


def delta(observed, expected):
    """Retain impossible predictions. Relative thresholds use positive observed denominators."""
    require(type(observed) is int and observed >= 0 and type(expected) is int)
    error = abs(expected - observed)
    return Counter(attempts=1, exact=int(error == 0), negative=int(expected < 0),
                   zero_observations=int(observed == 0), absolute_error=error,
                   over_ten_percent=int(observed > 0 and 10 * error > observed),
                   over_twice=int(expected > 0 and observed > 0 and max(expected, observed) > 2 * min(expected, observed)))


def panel(cases, phase):
    sums = {k: Counter() for k in FIELDS}
    eligible = 0
    for case in cases.values():
        if not case["eligible"]:
            continue
        eligible += 1
        for metric in FIELDS:
            observed = values(case[phase], WITH_DEFER, metric)
            for key in TESTS:
                c, s = key.split("/")
                guess = observed[f"{c}/scalar"] + observed[f"joined/{s}"] - observed[BASELINE]
                sums[metric].update(delta(observed[key], guess))
    require(eligible == 14 and len(cases) == 16)
    require(all(count["attempts"] == 126 for count in sums.values()))
    return sums


def summary(source):
    require(digest(source.read_bytes()) == SHA)
    records = read(source)
    require(records["order"] == list(WITH_DEFER) and set(records["panels"]) == {"1024", "16384"})
    results = {}
    totals = {k: Counter() for k in FIELDS}
    for size, group in records["panels"].items():
        for phase in REQUESTS:
            key = f"{size}/{phase}"
            results[key] = panel(group["cases"], phase)
            for field in FIELDS:
                totals[field].update(results[key][field])
    require(all(count["attempts"] == 504 for count in totals.values()))
    return dict(generated_summary=SHA, fields=totals, panels=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, summary(args.input))
