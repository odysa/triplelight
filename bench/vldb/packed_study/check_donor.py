#!/usr/bin/env python3
"""Independently reconcile logical donor work with physical OSP read deltas."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

import donor_plan as plan
import rank_checks
from check_comparison import (artifacts, check_builds, check_calls, check_frames,
                              check_inputs, require)
from check_gap import counters
from plan import FRAME_WINDOWS, LIMITS, STORES

REUSE = re.compile(r"packed_donor reused=(\d+) avoided_bytes=(\d+) avoided_rows=(\d+)")
RUN = re.compile(r"packed_run avoided_calls=(\d+) extra_bytes=(\d+)")
BOUNDARY_FIELDS = ("frames", "payload_bytes", "matched_rows", "frame_rows", "references")
BOUNDARY = re.compile(r"packed_boundary " + " ".join(k + r"=(\d+)" for k in BOUNDARY_FIELDS))
OSP = re.compile(r"block_cache osp hits=(\d+) misses=(\d+) pread_calls=(\d+) "
                 r"pread_bytes=(\d+) evictions=(\d+)")
CACHE = re.compile(r"block_cache (\S+) hits=(\d+) misses=(\d+) pread_calls=(\d+) "
                   r"pread_bytes=(\d+) evictions=(\d+)")
SLOTS = ("spo", "sop", "pso", "pos", "osp", "ops", "dictionary.term", "dictionary.id", "quads")


def traffic(lines, osp):
    costs = Counter()
    for name, line in zip(SLOTS, lines, strict=True):
        match = CACHE.fullmatch(line)
        require(match and match[1] == name, "missing or invalid cache slot")
        for field, n in zip(("calls", "bytes"), map(int, match.groups()[3:5]), strict=True):
            if name == "osp":
                require(n == osp["osp." + field], "inconsistent donor trace")
            else:
                costs[name + "." + field] = n
            costs["all." + field] += n
    return costs


def work(lines, arm, physical):
    patches = arm.endswith("-patch")
    ranked = patches or arm.endswith("-rank")
    arm = arm.removesuffix("-rank").removesuffix("-patch")
    variant = arm.removesuffix("-edge")
    base = variant.removesuffix("-carry").removesuffix("-run")
    has_donors = plan.KERNELS[base][0] in ("shared", "combined")
    stats = counters(lines, base)
    records = 0
    for line in lines:
        if line.startswith("packed_certificate"):
            rank_checks.parse(line, stats, ranked and has_donors)
        if line.startswith("packed_patch"):
            rank_checks.parse_patch(line, stats, patches and has_donors)
        if line.startswith("packed_boundary"):
            match = BOUNDARY.fullmatch(line)
            require(match and arm != variant, "unexpected boundary reuse")
            values = tuple(map(int, match.groups()))
            frames, payload, matched, rows, references = values
            require(1 <= frames <= 2 and frames <= matched <= rows - frames and
                    rows <= 256 * frames and references <= frames and
                    (has_donors or not references) and
                    27 * (frames-references) <= payload - 22*references <= 6171 * (frames-references),
                    "bad clipped endpoint")
            stats.update({"boundary."+k: v for k, v in zip(BOUNDARY_FIELDS, values, strict=True)})
        if line.startswith("packed_run"):
            match = RUN.fullmatch(line)
            require(match and has_donors and variant.endswith("-run"), "unexpected donor run")
            calls, extra = map(int, match.groups())
            require(calls > 0 and (extra == 0 or 27 <= extra <= 6171*calls), "bad raw overlap")
            stats["run.calls"] += calls
            stats["run.extra_bytes"] += extra
        if line.startswith("packed_donor"):
            match = REUSE.fullmatch(line)
            require(match and has_donors and base != variant, "unexpected donor reuse")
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
    require(stats["certificate.published"] + stats["patch.published"] <= stats["access.references"],
            "more ranks published than checked references")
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


def clipped(base, after, physical):
    """Rebuild the original demand from the surviving reads and memo hits."""
    def difference(k):
        return base[k] - after[k]

    def hit(k):
        return after["boundary." + k]

    reconciled = after.copy()
    for field in BOUNDARY_FIELDS:
        reconciled["access."+field] += reconciled.pop("boundary."+field, 0)
    reconciled["access.decoded_rows"] += hit("frame_rows")
    # When a clipped logical block uses a shared descriptor, the ordinary
    # decoder reads one or two OSP frames with no speculative retry.
    donor = difference("access.donor_bytes")
    rows = difference("access.donor_rows")
    osp, calls = difference("osp.bytes"), difference("osp.calls")
    expenses = ("access.donor_bytes", "access.donor_rows", "access.donor_decoded_rows",
                "read.requested_bytes", "materialized.triple_bytes", "osp.bytes", "osp.calls")
    changed = sorted(k for k in base.keys() | reconciled.keys() if k not in expenses
                     and base[k] != reconciled[k])
    if not changed:
        references = hit("references")
        require(27*references <= donor <= 12342*references and
                references <= rows <= 512*references and rows == difference("access.donor_decoded_rows"),
                "unexpected donor cost for clipped frames")
        require(difference("read.requested_bytes") == donor + hit("payload_bytes")
                and difference("materialized.triple_bytes") == 24*(rows + hit("frame_rows")),
                "wrong local or materialized cost")
        require(not physical or (osp == donor and calls == references),
                "OSP traffic differs from clipped demand")
    return dict(changed=changed, donor_delta=donor, donor_row_delta=rows,
                avoided_bytes=donor+hit("payload_bytes"), avoided_rows=rows+hit("frame_rows"),
                osp_delta=osp if physical else None, osp_call_delta=calls if physical else None)


def check_trace(iterator, answers, protocol=plan):
    detail, totals = {}, defaultdict(Counter)
    physical = {}
    for arm, query in protocol.traces():
        for kind in ("trace", "physical"):
            for cycle in (0, 1):
                row = next(iterator)
                require((row["kind"], row["group"], row["arm"], row["query"], row["cycle"]) ==
                        (kind, query, arm, query, cycle), "wrong diagnostic order")
                require(row["status"] == "ok" and row["typed"] == answers[query], "bad diagnostic")
                stats = work(row["events"], arm, kind == "physical")
                tag = f"{kind}/{arm}/{cycle}/{query}"
                detail[tag] = stats
                totals[f"{kind}/{arm}/{cycle}"].update(stats)
                if kind == "physical" and getattr(protocol, "ALL_SLOTS", False):
                    physical[tag] = traffic(row["cache"], stats)
                    totals[f"{kind}/{arm}/{cycle}"].update(physical[tag])
    pairs = {}
    for key, stats in detail.items():
        kind, arm, cycle, query = key.split("/")
        variant = arm.removesuffix("-edge")
        suffix = arm[len(variant):]
        if suffix:
            baseline = f"{kind}/{variant}/{cycle}/{query}"
            record = clipped(detail[baseline], stats, kind == "physical")
            pairs[key + "/over-encoded"] = record
            if key in physical:
                before, after = physical[baseline], physical[key]
                record.update(bytes_delta=before["all.bytes"]-after["all.bytes"],
                              calls_delta=before["all.calls"]-after["all.calls"])
                if record["bytes_delta"] != record["avoided_bytes"]:
                    record["changed"].append("all.bytes")
                if not 0 <= record["calls_delta"] - record["osp_call_delta"] <= stats["boundary.frames"]:
                    record["changed"].append("all.calls")
        if not variant.endswith(("-carry", "-run")):
            continue
        control = variant.removesuffix("-carry").removesuffix("-run")
        base = detail[f"{kind}/{control}{suffix}/{cycle}/{query}"]
        grouped = variant.endswith("-run")
        pairs[key] = paired(base, stats, kind == "physical", grouped)
        if grouped:
            unfused = detail[f"{kind}/{control}-carry{suffix}/{cycle}/{query}"]
            pairs[key + "/over-carry"] = paired(unfused, stats, kind == "physical", True)
    for name in ("shared-lane", "combined-words", "shared-reuse", "combined-reuse"):
        for kind in ("trace", "physical"):
            if name + "-edge" in protocol.POLICIES:
                require(totals[f"{kind}/{name}-edge/0"]["boundary.frames"] > 0,
                        f"no reused prefix bounds on {name}")
            require(totals[f"{kind}/{name}-carry/0"]["reuse.donors"] > 0,
                    f"no adjacent donor reuse on {name}")
            if name + "-run" in protocol.POLICIES:
                require(totals[f"{kind}/{name}-run/0"]["run.calls"] > 0,
                        f"no grouped donor reads on {name}")
    return dict(probes=len(detail), totals=totals, per_query=detail, paired=pairs, physical=physical,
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
