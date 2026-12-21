"""Reaggregate both archives without executing the complete proof search."""

import gzip
import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path

from . import experiment, minimax, refine, whole
from .validate import prove

ROOT = Path(__file__).resolve().parents[2] / "results/runtime-accounting/flow"
PIN = {
    "minimax-plan.json": "55fc669975663554433e7e2e44e53b8c13c08e7c4416ef2c15c53abcd5d661a4",
    "minimax-summary.json": "48e4689e2c724021ce8c3c8720d80962ffd9fa8669fd9673321047af7edd8ad3",
    "plan.json": "a1422cc8856e86b9b08c82b2f8e30273699e8bd516be525111bcf9b723f7cfa9",
    "summary.json": "bb5a2ec739e61cf805597986b27ee2db07b609bfb0b5e5bf501802282ada45f4",
}


def verified(name, recomputed):
    data = (ROOT / name).read_bytes()
    prove(sha256(data).hexdigest() == PIN[name], f"changed receipt {name}")
    expected = (json.dumps(recomputed, indent=2, sort_keys=True, default=str) + "\n").encode()
    prove(data == expected, f"reaggregation differs for {name}")


def previous_prices(summary, instance, before, after):
    setting, n, k, _, ratio = refine.arm(instance)
    summary["counts"][setting] += 1
    if before[0] is not None:
        prove(after is None, "unexpected follow-up cost for positive input")
        return
    a, b, raw = after
    prove([a, b] == before[3:5], "inconsistent archived costs")
    paid = Fraction(raw)
    for label in (setting, "all"):
        prices = summary["prices"].setdefault(label, {})
        experiment.stat(prices, "new_vs_old", paid, Fraction(before[5][-1]))
        experiment.stat(prices, "new_vs_full", paid, Fraction(before[5][0]))
        experiment.stat(prices, "new_vs_bound", paid, a * ratio)
        experiment.stat(prices, "whole_vs_clipped", b, a)
        experiment.stat(prices, "whole_vs_bound", b, a * whole.ratio(n, k))


def adversarial_prices(summary, name, instance, row):
    _, n, k, _, ratio = refine.arm(instance)
    a, b, values, limits = row
    prove(len(values) == len(limits) == 6, "wrong probability count")
    paid = Fraction(values[-1])
    prices = summary["adversaries"].setdefault(name, {})
    experiment.stat(prices, "new_vs_old", paid, Fraction(values[-2]))
    experiment.stat(prices, "new_vs_bound", paid, a * ratio)
    experiment.stat(prices, "whole_vs_bound", b, a * whole.ratio(n, k))


def receipts():
    verified("plan.json", experiment.registration())
    verified("minimax-plan.json", refine.registration())
    before = {"schema": 1, "families": {}}
    after = {"schema": 1, "counts": Counter(), "prices": {}, "adversaries": {}}
    old = sha256()
    new = sha256()
    with (
        gzip.open(ROOT / "raw.jsonl.gz", "rb") as first,
        gzip.open(ROOT / "minimax.jsonl.gz", "rb") as second,
    ):
        for family, instance, groups in experiment.prefixes():
            line = first.readline()
            old.update(line)
            prior = json.loads(line)
            line = second.readline()
            new.update(line)
            experiment.record(before["families"], family, instance, groups, prior)
            previous_prices(after, instance, prior, json.loads(line))
        prove(not first.readline(), "extra prior input")
        for entry, line in zip_longest(minimax.examples(), second):
            name, _, instance = entry
            new.update(line)
            adversarial_prices(after, name, instance, json.loads(line))
    before["uncompressed_sha256"] = old.hexdigest()
    after["uncompressed_sha256"] = new.hexdigest()
    verified("summary.json", before)
    verified("minimax-summary.json", after)


if __name__ == "__main__":
    receipts()
