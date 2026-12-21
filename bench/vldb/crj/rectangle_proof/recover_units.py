"""Compare native sorted-window recovery with the reference retained histories."""
from itertools import product
import json
from pathlib import Path
import re
import sys

from .frame_order import reconstruct
from .rent_units import Grid, fixture as weighted
from .traces import _expect
from .transfer import replay
from .transfer_units import fixture as history


def _restore(job, rows, columns, closure, policy):
    prefix = len(job.events)
    opened = sum(e[3] == "fr"[job.row] and e[6] is not None for e in job.events)
    visits, decisions, fields = replay(job, rows, columns, closure, "restore")
    fields["demand_sha256"] = reconstruct(job.events, prefix, visits, decisions)
    total = len(rows) + len(columns)
    size = 256 * total
    if policy == "recover":
        size = 32 * total + 128 * len(columns)
        fields.update(window_bytes=8 * len(rows), window_resumed=opened,
                      window_declined=False, window_released=0)
    fields.update(factor_request=2560 + size, factor_bytes=2560 + size)
    return visits, decisions, fields


def audit(lines):
    runs = {}
    for line in lines:
        header, _, body = line.partition("{")
        found = re.search(r"contact_recover (\w+) (\d+) (Row|Column) $", header)
        if found:
            name, size, sweep = found.groups()
            runs.setdefault((name, int(size), sweep), []).append(json.loads("{" + body))
    shapes = ("credit", "anchor", "decoy", "cached", "threshold", "evict")
    results = []
    for name, sweep in product(shapes, ("Row", "Column")):
        paired = name in ("credit", "anchor")
        n = 127 if paired else 192
        grid = Grid(name, n, sweep == "Column", make=weighted if paired else history, execute=_restore)
        plans = ("restore", "recover") if paired else ("recover",)
        signatures = set()
        for policy, log in zip(plans, runs.pop((name, n, sweep)), strict=True):
            expected, packing = grid.measure(policy)
            for field, value in expected.items():
                _expect(value, log[field], f"{name}/{sweep}/{policy} {field}")
            for k in log:
                if k.startswith(("history_", "rank_", "mask_", "rent_", "contact_", "window_")):
                    if k not in expected and not k.endswith("_ns"):
                        raise ValueError("untested native field " + k)
            signatures.add(expected["demand_sha256"])
            results.append(dict(shape=name, n=n, sweep=sweep, reference_count=grid.count,
                                optimum=grid.optimum, packing=packing,
                                observed_peak=log["peak_bytes"], **expected))
        if len(signatures) != 1:
            raise ArithmeticError("the row window changed the order")
    if runs:
        raise ValueError("unexpected capture")
    return results


if __name__ == "__main__":
    output = audit(Path(sys.argv[1]).read_text().splitlines())
    print(json.dumps(output, sort_keys=True, indent=2))
