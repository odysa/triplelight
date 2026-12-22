"""Compare eight mandatory sources on the same completed, independently matched OPTIONAL cases."""

import argparse
from collections import Counter
from pathlib import Path

from factor_compressed import ROOT_FIELDS, telemetry
from factor_compressed_receipts import confirmed, read
from factor_compressed_trials import TIERS, order, requests
from factor_compressed_verified import panel
from factor_diagnostic import encoded, write
from factor_filter_projection import partition
from factor_filter_trials import PRIMARY, SPLIT
from factor_filter_verified import HDT_PLAN, collect_controls, route
from factor_hdt_capture import choose
from factor_hdt_verified import replies
from factor_race_report import probes
from factor_scope import digest, mirror, require

MODES = (*PRIMARY, *SPLIT)
COUNTERS = ("seeks", "counts", "base_probes", *ROOT_FIELDS)


def partition_case(rows, answer):
    """Admission depends on all eight observations, never a subset favorable to one arm."""
    require(len(rows) == len(MODES))
    if answer["status"] != "ok":
        return "reference_unavailable"
    if any("number" in row and row["number"] != answer["count"] for row in rows):
        return "mismatch"
    if not all(confirmed(row) and "number" in row for row in rows):
        return "incomplete"
    suffixes = []
    for row in rows:
        logical = row["logical"]
        remainder = probes(logical) - logical["base_probes"]
        require(remainder >= 0)
        suffixes.append((remainder, {k: v for k, v in logical.items() if k not in COUNTERS}))
    return "common" if all(s == suffixes[0] for s in suffixes) else "different_suffix"


def direction(delta):
    return "less" if delta < 0 else "more" if delta > 0 else "equal"


def difference(before, after):
    a, b = before["physical"], after["physical"]
    work = probes(after["logical"]) - probes(before["logical"])
    require(work == after["logical"]["base_probes"] - before["logical"]["base_probes"])
    payload = b.get("payload_bytes", 0) - a.get("payload_bytes", 0)
    probe_price = "fewer" if work < 0 else direction(work)
    return dict(work=work, payload=payload, pair=f"{probe_price} probes, {direction(payload)} payload",
                reader=f"{route(before)} to {route(after)}")


def contrast(jobs, lookup, left, right):
    effects = [difference(lookup[job, left], lookup[job, right]) for job in jobs]
    return dict(cases=len(effects), probes=sum(r["work"] for r in effects),
                payload_bytes=sum(r["payload"] for r in effects), directions=Counter(r["pair"] for r in effects),
                readers=Counter(r["reader"] for r in effects))


def group(jobs, lookup, answers):
    decisions = {job: partition_case([lookup[job, mode] for mode in MODES], answers[job.query]) for job in jobs}
    matched = [job for job in jobs if decisions[job] == "common"]
    unpriced = []
    for job in jobs:
        if decisions[job] != "common":
            unpriced.extend(lookup[job, mode]["status"] for mode in MODES)
    controls = {mode: panel([lookup[job, mode] for job in matched]) for mode in MODES}
    pairs = {f"full64 to {mode}": contrast(matched, lookup, "full64", mode) for mode in MODES[1:]}
    for policy in ("fence", "hybrid"):
        target = policy + "64_split"
        for left in (policy + "64", policy + "256"):
            pairs[f"{left} to {target}"] = contrast(matched, lookup, left, target)
    pairs["hybrid64_split to fence64_split"] = contrast(matched, lookup, "hybrid64_split", "fence64_split")
    return dict(assigned=len(jobs), reasons=Counter(decisions.values()), excluded_outcomes=Counter(unpriced),
                common=digest(encoded([digest(job.query) for job in matched])), modes=controls, differences=pairs)


def targets(folder, jobs, modes, lookup):
    """A timeout may still leave a complete filter event without a completed query plan."""
    rows = {mode: Counter() for mode in modes}
    for i, (_, mode, job) in enumerate(order(jobs, tuple(modes))):
        record = lookup[job, mode]
        if record["status"] in ("window", "space"):
            rows[mode]["unstarted"] += 1
            continue
        location = folder / f"{i:03}"
        events, _ = telemetry((location / "trace").read_bytes(), (location / "decisions").read_bytes())
        _, streams = partition(events)
        target = streams.get("packed_filter", {}).get("mode") == "target"
        if confirmed(record):
            require(target == bool(record["physical"].get("separate_target_source_folds")))
        state = ("confirmed" if confirmed(record) else "provisional") if target else "no_observed_target"
        rows[mode][state] += 1
    return rows


def replay(jobs, checkout, receipts, hdt, private, evidence):
    require(digest((hdt / "schedule.json").read_bytes()) == HDT_PLAN)
    ledger, identity = replies(hdt, list(choose(checkout, receipts)))
    answers = {mirror(query): answer for query, answer in ledger.items()}
    require(set(answers) == {job.query for job in jobs})
    lookup, sources, charges = {}, {}, {}
    prior = None
    for key, modes in (("local", PRIMARY), ("split", SPLIT)):
        folder = private / key
        path = evidence / ("report.json" if key == "local" else "split-report.json")
        data = read(path)
        rows, proof = collect_controls(folder, jobs, key == "split")
        require({k: data[k] for k in proof} == proof and data["independent"] == identity)
        if prior:
            require(prior["worker"] == proof["worker"] and prior["receipts"] == data["primary"])
        lookup.update(rows)
        charges.update(targets(folder, jobs, modes, rows))
        sources[key] = digest(path.read_bytes())
        prior = proof
    by_tier = {tag: group([job for job in jobs if job.tier == tag], lookup, answers) for tag in TIERS}
    return dict(sources=sources, attempts=len(lookup), target_folds=charges,
                all=group(jobs, lookup, answers), groups=by_tier)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "receipts", "hdt", "private", "evidence", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    cases = list(requests(args.checkout, args.receipts))
    write(args.output, replay(cases, args.checkout, args.receipts, args.hdt, args.private, args.evidence))
