"""Audit necessary conditions for cold full postings on already recorded attempts."""

import argparse
from collections import Counter
from pathlib import Path

from factor_compressed import telemetry
from factor_compressed_trials import TIERS, order, register, requests
from factor_compressed_verified import reduce
from factor_diagnostic import encoded, write
from factor_scope import digest, require


def payload_room(events):
    """Largest single posting payload possible in any captured index."""
    capacities = []
    for event in events:
        if event.startswith("packed_pool "):
            entry = dict(item.split("=") for item in event.split()[1:])
            available = int(entry["bytes"]) - int(entry["directory"])
            capacities.append(available // 2 - int(entry["posting_header"]))
    require(len(capacities) == 4 and min(capacities) >= 0)
    return max(capacities)


def tests(low, high, room):
    # Dense has at most 8 distinct IDs per payload byte. In sparse
    # postings boundary IDs cost four bytes and an interior frame's
    # 256 distinct IDs require a fence difference of at least 256.
    require(0 < low <= high and room >= 0)
    return dict(floor=low < 512, skew=high > 16 * low, space=high > 8 * room)


def measured(folder):
    events, choices = telemetry((folder / "trace").read_bytes(), (folder / "decisions").read_bytes())
    room = payload_room(events)
    if not choices:
        return "inactive", None, "inactive", room
    info, = choices
    require(info["exact_inputs"] is True and info["arms"] in (2, 3))
    return info["operator"], info["inputs"], info["outcome"], room


def classify(forced, auto):
    picker, ends, outcome, limit = forced
    selector, auto_ends, observed, auto_limit = auto
    require((auto_ends, auto_limit) == (ends, limit))
    if ends is None:
        require(forced == auto)
        return ("inactive", "inactive", limit)
    require(picker == "Packed" and outcome in ("Accepted", "Declined"))
    require((selector == "Cursor" and observed == "Planned") or
            (selector == "Packed" and observed == outcome))
    rejected = [name for name, failed in tests(*ends, limit).items() if failed]
    require(not rejected or outcome == "Declined")
    reason = "+".join(rejected) if rejected else ("accepted" if outcome == "Accepted" else "unresolved")
    return reason, selector, limit


def table(items):
    return dict(n=len(items), categories=Counter(kind for kind, _, _ in items),
                cursor=Counter(kind for kind, method, _ in items if method == "Cursor"),
                limits=sorted({room for _, _, room in items}))


def audit(folder, jobs, report):
    # Re-run the original validator and bind this analysis to exactly
    # those private files, including unpriced or absent decisions.
    require(report == encoded(reduce(folder, jobs, register(jobs))))
    data = {}
    for i, (_, mode, job) in enumerate(order(jobs)):
        if mode.endswith(("/auto", "/packed")):
            data[job, mode] = measured(folder / f"{i:03}")
    by_tier = {tier: [] for tier in TIERS}
    for job in jobs:
        forced = data[job, "joined/packed"]
        auto = data[job, "joined/auto"]
        require(data[job, "follow/packed"] == forced and data[job, "follow/auto"] == auto)
        by_tier[job.tier].append(classify(forced, auto))
    return dict(report=digest(report), all=table(sum(by_tier.values(), [])),
                groups={tier: table(rows) for tier, rows in by_tier.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("queries", "receipts", "private", "report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    jobs = list(requests(args.queries, args.receipts))
    write(args.output, audit(args.private, jobs, args.report.read_bytes()))
