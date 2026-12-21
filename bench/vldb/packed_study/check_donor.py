#!/usr/bin/env python3
"""Independently reconcile logical donor work with physical OSP read deltas."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

import donor_plan as plan
from check_comparison import (artifacts, check_builds, check_calls, check_frames,
                              check_inputs, require)
from check_gap import counters
from plan import FRAME_WINDOWS, LIMITS, STORES

REUSE = re.compile(r"packed_donor reused=(\d+) avoided_bytes=(\d+) avoided_rows=(\d+)")
RUN = re.compile(r"packed_run avoided_calls=(\d+) extra_bytes=(\d+)")
OSP = re.compile(r"block_cache osp hits=(\d+) misses=(\d+) pread_calls=(\d+) "
                 r"pread_bytes=(\d+) evictions=(\d+)")


def work(lines, arm, physical):
    base = arm.removesuffix("-carry").removesuffix("-run")
    has_donors = plan.POLICIES[base][0] in ("shared", "combined")
    stats = counters(lines, base)
    records = 0
    for line in lines:
        if line.startswith("packed_run"):
            match = RUN.fullmatch(line)
            require(match and has_donors and arm.endswith("-run"), "unexpected donor run")
            calls, extra = map(int, match.groups())
            require(calls > 0 and (extra == 0 or 27 <= extra <= 6171*calls), "bad raw overlap")
            stats["run.calls"] += calls
            stats["run.extra_bytes"] += extra
        if line.startswith("packed_donor"):
            match = REUSE.fullmatch(line)
            require(match and has_donors and base != arm, "unexpected donor reuse")
            n, size, rows = map(int, match.groups())
            require(n > 0 and rows == 256*n and 27*n <= size <= 6171*n, "bad donor reuse")
            stats["reuse.donors"] += n
            stats["reuse.bytes"] += size
            stats["reuse.rows"] += rows
        if line.startswith("block_cache"):
            match = OSP.fullmatch(line)
            require(match and physical, "unexpected physical line")
            records += 1
            for field, n in zip(("hits", "misses", "calls", "bytes", "evictions"),
                                match.groups(), strict=True):
                stats["osp." + field] = int(n)
    require(records == int(physical), "missing or duplicate OSP counters")
    require(stats["reuse.donors"] <= stats["access.shared_frames"] and
            stats["reuse.rows"] <= stats["access.donor_rows"], "reuse exceeds verified inputs")
    require(16*stats["run.calls"] <= 15*stats["access.references"], "excess coalesced reads")
    if physical:
        require(stats["osp.bytes"] >= stats["access.donor_bytes"] and
                stats["osp.calls"] + stats["run.calls"] >=
                stats["access.references"] + stats["access.donor_retries"],
                "OSP reads do not cover projection")
    return stats


def paired(base, carried, physical, grouped=False):
    """Separate a demand change from an accounting or physical read error."""
    def delta(key):
        return carried[key] - base[key]

    def demand(row):
        return Counter({k: v for k, v in row.items() if not k.startswith(("reuse.", "run."))})

    saved = delta("reuse.bytes") + delta("run.extra_bytes")
    rows = delta("reuse.rows")
    before, after = demand(base), demand(carried)
    osp = before.pop("osp.bytes", 0) - after.pop("osp.bytes", 0)
    donor = before.pop("access.donor_bytes", 0) - after.pop("access.donor_bytes", 0)
    skipped = before.pop("access.donor_rows", 0) - after.pop("access.donor_rows", 0)
    requested = before.pop("read.requested_bytes", 0) - after.pop("read.requested_bytes", 0)
    if grouped:
        calls = before.pop("osp.calls", 0) - after.pop("osp.calls", 0)
        # A short local span can need up to 12,342 extra transient bytes.
        # Capacity changes are not reductions in requested logical work.
        states = ("workspace.admitted", "workspace.declined")
        workspace = {key: after.pop(key + ".scratch", 0) - before.pop(key + ".scratch", 0)
                     for key in states}
    changed = sorted(k for k in before.keys() | after.keys() if before[k] != after[k])
    if not changed:
        require(donor == requested == saved and rows == skipped, "donor work does not reconcile")
        require(not physical or osp == saved, "physical OSP saving differs from logical saving")
        require(not physical or not grouped or calls == delta("run.calls"),
                "physical OSP calls differ from run estimate")
        require(not grouped or all(0 <= workspace[k] <= 12342 * after[k] for k in states),
                "run transient budget exceeded")
    record = dict(changed=changed, avoided_bytes=saved, donor_delta=donor,
                  osp_delta=osp if physical else None, avoided_rows=rows)
    if grouped:
        record.update(avoided_calls=delta("run.calls"), extra_bytes=delta("run.extra_bytes"),
                      osp_call_delta=calls if physical else None, scratch_delta=workspace)
    return record


def check_trace(iterator, answers, protocol=plan):
    detail, totals = {}, defaultdict(Counter)
    for arm, query in protocol.traces():
        for kind in ("trace", "physical"):
            for cycle in (0, 1):
                row = next(iterator)
                require((row["kind"], row["group"], row["arm"], row["query"], row["cycle"]) ==
                        (kind, query, arm, query, cycle), "wrong diagnostic order")
                require(row["status"] == "ok" and row["typed"] == answers[query], "bad diagnostic")
                stats = work(row["events"], arm, kind == "physical")
                detail[f"{kind}/{arm}/{cycle}/{query}"] = stats
                totals[f"{kind}/{arm}/{cycle}"].update(stats)
    pairs = {}
    for key, stats in detail.items():
        kind, arm, cycle, query = key.split("/")
        if not arm.endswith(("-carry", "-run")):
            continue
        control = arm.removesuffix("-carry").removesuffix("-run")
        base = detail[f"{kind}/{control}/{cycle}/{query}"]
        grouped = arm.endswith("-run")
        pairs[key] = paired(base, stats, kind == "physical", grouped)
        if grouped:
            unfused = detail[f"{kind}/{control}-carry/{cycle}/{query}"]
            pairs[key + "/over-carry"] = paired(unfused, stats, kind == "physical", True)
    for name in ("shared-lane", "combined-words", "shared-reuse", "combined-reuse"):
        for kind in ("trace", "physical"):
            require(totals[f"{kind}/{name}-carry/0"]["reuse.donors"] > 0,
                    f"no adjacent donor reuse on {name}")
            if name + "-run" in protocol.POLICIES:
                require(totals[f"{kind}/{name}-run/0"]["run.calls"] > 0,
                        f"no grouped donor reads on {name}")
    return dict(probes=len(detail), totals=totals, per_query=detail, paired=pairs,
                changed_demand=sorted(k for k, v in pairs.items() if v["changed"]))


def summarize(manifest, frames, samples, protocol=plan):
    require(manifest["version"] == protocol.VERSION and manifest["frame_windows"] == FRAME_WINDOWS,
            "wrong donor trial")
    require(manifest["builds"] == list(STORES + STORES[::-1]), "wrong deployment order")
    require(manifest["policies"] == {k: list(v) for k, v in protocol.POLICIES.items()}, "wrong gates")
    require(manifest["evict"] is False or (manifest["evict"] is True and manifest["system"] == "Linux"),
            "wrong residency protocol")
    answers = check_inputs(manifest, protocol.extra)
    rows = iter(samples)
    try:
        builds, identities = check_builds(rows, manifest["builds"])
        check_frames(frames, identities)
        calls = check_calls(rows, answers, schedule=protocol.sessions, panels=protocol.PANELS,
                            evict=manifest["evict"], controls=protocol.controls)
        traces = check_trace(rows, answers, protocol)
    except StopIteration as exc:
        raise ValueError("incomplete campaign") from exc
    require(next(rows, None) is None, "extra campaign records")
    attempts = sum(row["calls"] for row in calls["timings"].values())
    require(attempts == len(list(protocol.sessions())) * (LIMITS["runs"] + 1), "missing worker calls")
    return dict(commits=manifest["commits"], builds=builds, attempts=attempts, completed=attempts,
                evict=manifest["evict"], diagnostics=traces, **calls)


def verify(root):
    data = artifacts(root, ("setup.json", "samples.jsonl", "frames.json"))
    return summarize(json.loads(data["setup.json"]), json.loads(data["frames.json"]),
                     map(json.loads, data["samples.jsonl"].splitlines()))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2, sort_keys=True))
