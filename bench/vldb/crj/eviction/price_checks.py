"""Verify temporal intervals against the finite ledger, preserving all gaps."""
import gzip
import hashlib
import json
from collections import Counter

from .checks import TARGET, _graphs, _grids, require
from .intervals import bounds


def run():
    ledger = gzip.decompress((TARGET / "checks.jsonl.gz").read_bytes())
    frozen = json.loads((TARGET / "checks.json").read_bytes())
    require(hashlib.sha256(ledger).hexdigest() == frozen["ledger_sha256"], "wrong state ledger")
    reference = iter(map(json.loads, ledger.splitlines()))
    results = {}
    for family, cases in (("grid", _grids()), ("graph", _graphs())):
        tally = {h: Counter() for h in (1, 2, 4)}
        gaps = []
        for i, (rows, certs, _) in enumerate(cases):
            key, index, _, *fields = next(reference)
            require((key, index) == (family, i), "wrong case order")
            for h, exact in zip(tally, fields):
                counts = tally[h]
                interval = bounds(rows, certs, h)
                require((interval is None) == (exact is None), "inconsistent refusal")
                if exact is None:
                    counts["infeasible"] += 1
                    continue
                require(interval.lower <= exact <= interval.upper, "invalid interval")
                counts["cuts"] += interval.cuts
                if interval.lower == interval.upper:
                    counts["exact"] += 1
                    continue
                counts["open"] += 1
                refined = bounds(rows, certs, h, branches=7)
                require(interval.lower <= refined.lower <= exact <= refined.upper <= interval.upper,
                        "invalid branch decomposition")
                counts["additional_cuts"] += refined.cuts - interval.cuts
                counts["branches"] += refined.branches
                counts["closed_by_branching"] += refined.lower == refined.upper
                gaps.append([i, h, exact, interval.lower, interval.upper, refined.lower, refined.upper])
        results[family] = dict(counts=tally, gaps=gaps)
    require(next(reference, None) is None, "unused calendar records")
    return json.dumps(
        dict(ledger_sha256=frozen["ledger_sha256"], passes=8, branch_limit=7, results=results,
             gap_columns=["number", "capacity", "optimum", "lower", "upper", "new_lower", "new_upper"]),
        indent=2, sort_keys=True,
    )


if __name__ == "__main__":
    print(run())
