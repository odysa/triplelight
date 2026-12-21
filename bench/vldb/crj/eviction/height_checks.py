"""Compare swept prefix replay to independently checked dynamic offline costs."""
import argparse
from collections import Counter
from dataclasses import asdict
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path

from . import checks, heights
from .schedule import replay
from .traversal import execute


TARGET = checks.TARGET / "heights"
PAIRS = ((2, 1), (3, 2), (4, 2), (5, 4), (6, 4), (8, 4))
FIELDS = tuple(asdict(heights.Charges()))


def evidence():
    raw = gzip.decompress((checks.TARGET / "checks.jsonl.gz").read_bytes())
    index = json.loads((checks.TARGET / "checks.json").read_bytes())
    checks.require(hashlib.sha256(raw).hexdigest() == index["ledger_sha256"], "wrong eviction ledger")
    for line in raw.splitlines():
        yield dict(zip(index["columns"], json.loads(line), strict=True))


def audit(budget, stats, optimum):
    k, m = budget.online, budget.width
    q = stats.events - stats.backtracks
    checks.require(0 <= q <= stats.peak, "final live state")
    checks.require(stats.peak <= k and stats.counters <= budget.mass + 2, "space")
    checks.require(budget.shrink * stats.decrements <= 2 * stats.repairs, "shrink charge")
    checks.require(stats.events <= stats.repairs + (k - 1) * stats.decrements + q, "sweep charge")
    checks.require(stats.idle <= stats.repairs and stats.switches <= stats.repairs, "repair counts")
    if optimum is not None:
        checks.require(not stats.refused, "refused a feasible stream")
        checks.require(stats.repairs + stats.decrements + q <= m * (m + 2) * optimum, "height potential")
        checks.require(stats.events <= budget.factor * optimum, "competitive guarantee")


def scenarios():
    for family, cases in (("grid", checks._grids()), ("graph", checks._graphs())):
        for index, case in enumerate(cases):
            yield family, index, case


def trial(rows, certs, observation, k, h, record, totals):
    budget = heights.Budget(k, h)
    optimum = record[f"opt{h}"]
    stats = heights.replay(rows, certs, k, h)
    audit(budget, stats, optimum)
    if observation:
        graph, cfg, truth = observation
        output, actual = execute(graph, rows, k, h, scheduler=heights.serve, **cfg)
        checks.require(actual == stats, "hidden thresholds disagree with live cursors")
        checks.require(output == (None if stats.refused else truth), "closure")
    if k in (2, 4) and not stats.refused:
        checks.require(record[f"opt{k}"] is not None and record[f"opt{k}"] <= stats.events, "undercut")
    totals["complete"] += not stats.refused
    totals["refused"] += stats.refused
    totals["abandoned"] += stats.events if stats.refused else 0
    totals["all_repairs"] += stats.repairs
    totals["all_idle"] += stats.idle
    totals["all_events"] += stats.events
    if optimum is not None:
        totals["compared"] += 1
        totals["paid"] += stats.events
        totals["repairs"] += stats.repairs
        totals["decrements"] += stats.decrements
        totals["optimum"] += optimum
        if optimum:
            totals["worst"] = max(totals["worst"], Fraction(stats.events, optimum))
        # Same online capacity on the same feasible set.
        near = replay(rows, certs, k, "near")
        checks.require(not near.refused, "near refused")
        totals["near"] += near.events
        totals["wins"] += stats.events < near.events
        totals["losses"] += stats.events > near.events
        if 2 * h <= k:
            flush = replay(rows, certs, k, "flush")
            checks.require(not flush.refused, "flush refused")
            totals["flush"] += flush.events
    return list(asdict(stats).values())


def run():
    ledger = bytearray()
    results = {case: {f"{k}/{h}": Counter() for k, h in PAIRS} for case in checks.CASES}
    for (family, i, case), record in zip(scenarios(), evidence(), strict=True):
        checks.require((family, i) == (record["family"], record["number"]), "order")
        data = [trial(*case, k, h, record, results[family][f"{k}/{h}"]) for k, h in PAIRS]
        ledger.extend(json.dumps([family, i, *data], separators=(",", ":")).encode() + b"\n")
    for summary in results.values():
        for mode in summary.values():
            mode["worst"] = str(mode["worst"])
    report = dict(comparisons=results, fields=FIELDS, pairs=PAIRS,
                  ledger_sha256=hashlib.sha256(ledger).hexdigest())
    return json.dumps(report, indent=2, sort_keys=True) + "\n", ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report, ledger = run()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "checks.jsonl.gz").write_bytes(gzip.compress(ledger, mtime=0))
        (args.output / "checks.json").write_text(report)
    else:
        checks.require((TARGET / "checks.json").read_text() == report, "report")
        checks.require(gzip.decompress((TARGET / "checks.jsonl.gz").read_bytes()) == ledger, "ledger")
        print(report, end="")


if __name__ == "__main__":
    main()
