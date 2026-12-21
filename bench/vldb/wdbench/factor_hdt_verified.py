"""Compare independent HDT cardinalities with a complete earlier worker capture."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from audit_pack import sha
from factor_compressed_receipts import read, replay
from factor_compressed_trials import MODES, TIERS, order, requests, register as worker_plan
from factor_diagnostic import encoded, write
from factor_hdt_capture import capture, choose, pressure, register
from factor_hdt_oracle import COUNTERS, STATES, verdict
from factor_scope import digest, mirror, observations_for, pinned, require

FAILURES = {*STATES, "client_timeout", "transport_error", "interrupted", "space", "window"}


def replies(directory, selection):
    require(read(directory / "schedule.json") == register(selection))
    complete = read(directory / "complete.json")
    require(complete["classes"] and all(sha(value) for value in complete["classes"].values()))
    archive = directory / "responses"
    records = {}
    for i, item in enumerate(selection):
        packet = read(archive / f"{i}.json")
        require(packet["query"] == digest(item.query))
        reply = packet["reply"]
        require(reply["status"] in FAILURES | {"ok"})
        files = [archive / f"{i}.{name}" for name in ("scalar", "bag")]
        scalar, bag = (path.read_bytes() if path.exists() else None for path in files)
        records[item.query] = verdict(reply, scalar, bag, set(item.variables))
    require(Counter(item["status"] for item in records.values()) == complete["outcomes"])
    hashes = [(p.name, digest(p.read_bytes())) for p in sorted(archive.iterdir())]
    return records, dict(receipts=digest(encoded(hashes)), version=complete["version"],
                         classes=digest(encoded(complete["classes"])))


def worker_data(checkout, receipts, directory):
    items = list(requests(checkout, receipts))
    require(read(directory / "schedule.json") == worker_plan(items))
    observed, hashes = {}, []
    for i, (_, mode, job) in enumerate(order(items)):
        packet = read(directory / f"{i:03}.json")
        row = replay(directory / f"{i:03}", packet, mode, job)
        observed[job.query, mode] = row
        hashes.append(row)
    require(len(observed) == 423)
    return observed, digest(encoded(hashes))


def reference_details(records, controls, reference):
    detail, counts, counters = Counter(), Counter(), Counter()
    for target in controls:
        row = records[target.query]
        counts[row["status"]] += 1
        if row["status"] == "ok":
            counters.update(row["counters"])
            detail[row["bag_status"]] += 1
            detail["complete_scalars"] += 1
            detail["two_components"] += int(row["counters"]["components"] == 2)
            detail["over_u64"] += int(row["count"] >= 1 << 64)
            answer, length = reference[target.query]
            if target.tier != "open":
                detail["length_match" if row["count"] == length else "length_mismatch"] += 1
            if target.tier == "typed":
                detail["bag_match" if row.get("bag", {}).get("typed") == answer else "bag_mismatch"] += 1
            if target.tier == "blank":
                detail["blank_responses"] += int(row.get("bag", {}).get("status") == "unsupported_bnode"
                                                  or bool(row.get("bag", {}).get("blank_nodes")))
    require(sum(counts.values()) == len(controls))
    return dict(assigned=len(controls), outcomes=counts, checks=detail,
                work={k: counters[k] for k in COUNTERS})


def comparisons(records, controls, reference, engine):
    details = reference_details(records, controls, reference)
    modes = {m: Counter() for m in MODES}
    for target in controls:
        row = records[target.query]
        for mode in MODES:
            previous = engine[mirror(target.query), mode]
            if row["status"] != "ok":
                status = "no_reference"
            elif "number" not in previous:
                status = "worker_" + previous["status"]
            elif previous["number"] == row["count"]:
                status = "match"
            else:
                status = "mismatch"
            modes[mode][status] += 1
    require(all(sum(row.values()) == len(controls) for row in modes.values()))
    return dict(details, workers=modes)


def reduce(checkout, receipts, directory, workers, expected):
    selection = list(choose(checkout, receipts))
    independent, private = replies(directory, selection)
    pool = pinned(checkout)
    _, jena, lengths = observations_for(pool, receipts)
    reference = {c.query: (jena[c.key], lengths[c.key]) for c in pool}
    engine, ledger = worker_data(checkout, receipts, workers)
    require(ledger == expected["receipts"] and expected["frozen"] == read(workers / "schedule.json"))
    groups = {tier: comparisons(independent, [j for j in selection if j.tier == tier], reference, engine)
              for tier in TIERS}
    return dict(schedule=register(selection), private=private, worker_receipts=ledger, groups=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture", "reduce"))
    for field in ("queries", "receipts", "output"):
        parser.add_argument(field, type=Path)
    for field in ("private", "workers", "comparison", "hdt", "index", "tool"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--stop", help="UTC cutoff, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    targets = list(choose(args.queries, args.receipts))
    frozen = register(targets)
    if args.mode == "register":
        write(args.output, frozen)
    elif args.mode == "reduce":
        result = reduce(args.queries, args.receipts, args.private, args.workers, read(args.comparison))
        write(args.output, result)
    else:
        stop = datetime.fromisoformat(args.stop).replace(tzinfo=timezone.utc).timestamp()
        require(args.output.read_bytes() == encoded(frozen))
        require(pressure(args.private.parent, stop) is None)
        capture(args.private, targets, args.hdt, args.index, args.tool, stop)
