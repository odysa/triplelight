#!/usr/bin/env python3
"""Check the full Waves 61–62 grid and summarize successful ID timings."""
import argparse
import json
import math
from pathlib import Path

from check_join_limits import check, fixture, require


def summarize(series, workers, budget, times, overrides):
    paired = [values for name, values in times.items() if name not in overrides]
    a, b = map(sum, zip(*paired))
    wins = sum(y < x for x, y in paired)
    ratio = math.exp(sum(math.log(x / y) for x, y in paired) / len(paired))
    print(f"| {series} | {workers} | {budget} | {len(paired)} | {a:.3f} → {b:.3f} "
          f"| {wins} | {ratio:.3f} | {len(overrides)} |")


def run(root):
    identities, programs = {}, {}
    # Repeated labels must bind to the same executable across comparisons.
    grids = [
        ("membership", 8, 7, [
            ("member62", "base", "compact"),
            ("members", "guard", "guarded"),
            ("union61", "guard", "both"),
        ]),
        ("anchor", 64, 5, [
            ("anchor62", "before", "anchored"),
            ("union62", "before", "both"),
        ]),
    ]
    attempts = completed = 0
    for suite, upper, repeats, comparisons in grids:
        wire = {}
        for budget in (upper, 1):
            graph, overrides = fixture(suite, budget)
            for series, left, right in comparisons:
                for workers in (1, 4):
                    data = json.loads((root / f"{series}-{budget}-{workers}.json").read_bytes())
                    require(data["suite"] == suite and data["runs"] == repeats, "grid mismatch")
                    require(data["threads"] == str(workers) and data["boot"], "missing worker or boot ID")
                    for field in ("builder", "kernel", "machine", "boot"):
                        require(identities.setdefault(field, data[field]) == data[field], f"changed {field}")
                    manifest = data["manifest_sha256"]
                    require(identities.setdefault(suite, manifest) == manifest, "changed store")
                    policy = data["policy"]
                    require(identities.setdefault((suite, budget), policy) == policy, "changed policy")
                    for arm, name in (("A", left), ("B", right)):
                        program = data["binaries"][arm]
                        require(programs.setdefault(name, program) == program, "changed binary")
                    times = check(data, graph, wire, memory_mb=budget, overrides=overrides)
                    summarize(series, workers, budget, times, overrides)
                    for block in data["blocks"]:
                        require(block["samples"][-1]["status"] == "ok", "no final successful answer")
                        attempts += len(block["samples"])
                        completed += sum(row["status"] == "ok" for row in block["samples"])
    require(len(set(programs.values())) == len(programs), "reused executable")
    print(f"{attempts:,} calls, {completed:,} complete, {attempts - completed:,} expected refusals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
