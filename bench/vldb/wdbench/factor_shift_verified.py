"""Masked scalar probe reconstruction on the frozen 16-arm comparison. No store access."""

import argparse
from pathlib import Path

from factor_compressed_cases import WITH_DEFER
from factor_compressed_receipts import read, replay
from factor_compressed_trials import order, requests
from factor_defer_verified import assignment
from factor_diagnostic import encoded, write
from factor_scope import digest, require
from factor_shift import BASIS, TESTS, report, seal


def cells(folder, jobs, allowed):
    require(read(folder / "schedule.json") == assignment(jobs))
    rows = {}
    for i, (_, mode, job) in enumerate(order(jobs, WITH_DEFER)):
        if mode in allowed:
            packet = read(folder / f"{i:03}.json")
            rows[job, mode] = replay(folder / f"{i:03}", packet, mode, job)
    require(len(rows) == len(jobs) * len(allowed))
    return rows


def calibration(jobs, controls):
    require(len(jobs) == 47 and len(BASIS) == 7 and len(TESTS) == 9)
    predictions, commitment = seal(jobs, controls)
    receipt = digest(encoded(list(controls.values())))
    return predictions, dict(schedule=assignment(jobs)["schedule"], controls=list(BASIS),
                             held_out=list(TESTS), observed=len(controls), basis_receipts=receipt,
                             predictions=len(predictions), forecast=commitment)


def reduce(folder, jobs, commitment, baseline):
    controls = cells(folder, jobs, BASIS)
    predictions, identity = calibration(jobs, controls)
    require(identity == read(commitment))
    observed = cells(folder, jobs, TESTS)
    panel = read(baseline)
    require(read(folder / "schedule.json") == panel["frozen"])
    require(read(folder / "complete.json")["worker"] == panel["worker"])
    rows = controls | observed
    receipts = [rows[job, mode] for _, mode, job in order(jobs, WITH_DEFER)]
    require(len(receipts) == 752 and digest(encoded(receipts)) == panel["receipts"])
    return dict(capture=digest(baseline.read_bytes()), sealed=digest(commitment.read_bytes()),
                results=report(jobs, predictions, observed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("queries", "receipts", "folder", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--commitment", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    pool = list(requests(args.queries, args.receipts))
    if args.commitment is None:
        require(args.baseline is None)
        _, evidence = calibration(pool, cells(args.folder, pool, BASIS))
    else:
        require(args.baseline is not None)
        evidence = reduce(args.folder, pool, args.commitment, args.baseline)
    write(args.output, evidence)
