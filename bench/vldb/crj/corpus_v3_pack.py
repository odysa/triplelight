#!/usr/bin/env python3
"""Verify exact worker, receipt, slot, log and typed-answer bindings before v3 publication."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import corpus
import corpus_cohort_pack as panel
import corpus_controls as v2
import corpus_pack as cp
import corpus_v3_controls as v3
from corpus_pack import digest, parse, require, same, sha, uint

SHARED = {"items", "edge_items", "reused", "reused_edges"}
DEBT = {"deferred", "repaid"}
PRICES = {"alpha", "dual", "funded"}


def work(row, arm, settings):
    extra = set()
    if arm.startswith("defer-"):
        extra.update(DEBT)
    if arm.startswith(("memo-", "union-", "seal-", "weighted")):
        extra.update(SHARED)
    if arm.startswith("weighted"):
        extra.update(PRICES)
    if arm.startswith("seal-"):
        extra.add("sealed")
    if "factor_request" in row:
        require(settings["factor"] or settings["crj"] == "auto", "unexpected factor reservation")
        extra.update(("factor_request", "factor_bytes"))
    reasons = {"producer"} if settings["domain"] else set()
    panel.batch_envelope(row, arm, settings, extra, reasons)
    if "factor_request" in row:
        require(row["factor_request"] > 0 and row["factor_bytes"] in (0, row["factor_request"]),
                "factor reserve accounting")
    if "alpha" in row:
        require(row["alpha"] == int(arm.split("-")[0][8:]), "wrong miss price")
    events, rounds = row["events"], row["rounds"]
    if "items" in row:
        require(row["items"] + row["reused"] == events and row["edge_items"] + row["reused_edges"] == row["edges"]
                and row["edge_items"] <= row["items"] and row["reused_edges"] <= row["reused"],
                "posting accounting")
    # A resource fallback can abandon a half-finished round. Retain all
    # counters but withhold complete-round and dual interpretations.
    if row["fallback"]:
        return
    if not row["eligible"]:
        require(not any(row[k] for k in extra - {"alpha"}), "inactive billed work")
        return
    if "items" in row:
        require(row["seeks"] == row["items"], "physical seek accounting")
    if "deferred" in row:
        require(row["repaid"] <= row["deferred"] <= rounds
                and events + row["deferred"] - row["repaid"] == 2 * rounds, "unbalanced deferred work")
    elif "alpha" in row:
        alpha, funded, dual = row["alpha"], row["funded"], row["dual"]
        require(rounds <= events <= 2 * rounds and rounds <= dual <= (1 + alpha) * rounds
                and row["items"] <= funded and events + alpha * funded <= 2 * dual, "unbalanced weighted work")
    elif arm.startswith(("union-", "seal-")):
        require(row["items"] == 2 * rounds and row.get("sealed", 0) <= row["pairs"], "union rounds")
    elif row["strategy"] in ("paired", "meeting") or arm.startswith("memo-"):
        require(events == 2 * rounds, "unfinished round")


def stream(name, data, settings):
    if name == "domain":
        require(isinstance(data, list), "domain stream")
        for r in data:
            fields = {"rows", "width", "reserved", "subjects", "groups", "pivots", "emitted"}
            require(r.keys() == fields | {"strategy", "complete"} and type(r["complete"]) is bool
                    and all(uint(r[k]) for k in fields) and r["strategy"] == settings["domain"], "domain counters")
    elif name == "bridge":
        # Both use the same bit-frontier meter. The log files and setting
        # checks remain disjoint under the combined policy.
        v2.stats("support", data, {"support": settings["bridge"]})
    else:
        v2.stats(name, data, settings)


def records(files, name):
    raw = files[name]
    require(not raw or raw.endswith("\n"), "partial JSONL")
    return [parse(line) for line in raw.splitlines()]


def samples(files, meta):
    rows = iter(records(files, "samples.jsonl"))
    groups, workers = defaultdict(list), defaultdict(list)
    for i, (block, arm) in enumerate(meta["schedule"]):
        settings = meta["policy_controls"][arm]
        channels = v2.streams(meta, arm)
        for key in meta["query_sha256"]:
            r = next(rows, None)
            slot = (i, block, arm, key, 0)
            require(r and same([r[k] for k in ("worker", "block", "arm", "id", "repeat")], slot),
                    "missing, extra or reordered slot")
            panel.sample_envelope(r, meta, channels)
            if meta["diagnostics"]:
                for b in r["batches"]:
                    work(b, arm, settings)
                for name in channels:
                    stream(name, r[name + "_stats"], settings)
            groups[arm].append(r)
            workers[i].append(r)
        if meta["diagnostics"]:
            for name in ("events", *channels):
                field = "batches" if name == "events" else name + "_stats"
                logged = records(files, f"{name}-{i}.jsonl")
                require(same(logged, [v for r in workers[i] for v in r[field]]), "unbound diagnostic stream")
    require(next(rows, None) is None, "extra slot")
    return groups, workers


def validate(run, tag, observer):
    keys, options = v3.contract(tag, observer)
    machine = v3.MACHINES[v3.machine(tag)]
    files = run["files"]
    expected = {"format", "tag", "archive_sha256", "boot_sha256", "trial_boot_sha256", "utc_seconds",
                "files", "transfer_sha256"}
    require(run.keys() == expected and run["format"] == "crj-cohort-v1" and run["tag"] == tag
            and files.keys() == panel.members(options) and sha(run["archive_sha256"]) and sha(run["trial_boot_sha256"])
            and observer["boot_sha256"] == v3.MACHINES["wd2"]["boot"]
            and run["boot_sha256"] == machine["boot"] and run["trial_boot_sha256"] == machine["trial_boot"]
            and same(run["transfer_sha256"], machine["transfer"]),
            "invalid v3 identity")
    meta = parse(files["manifest.json"])
    stamp = panel.manifest(meta, keys, options, observer)
    require(meta["boot_sha256"] == run["trial_boot_sha256"] and stamp == run["utc_seconds"]["receipt"],
            "trial boot or time")
    done = parse(files["complete.json"])
    hashes = {k: digest(v.encode()) for k, v in files.items() if k != "complete.json"}
    require(done.keys() == {"counts", "digests"} and hashes == done["digests"], "v3 file drift")
    groups, workers = samples(files, meta)
    totals = Counter(r["status"] for rows in groups.values() for r in rows)
    require(same(done["counts"], totals), "status count drift")
    v2.validate_references(groups, v3.inputs(observer)["checked-v2.json"]["answers"])
    cp.check_windows(run["utc_seconds"], sum(r["wall_ns"] for rows in groups.values() for r in rows))
    return meta, groups, panel.workers(meta, workers, records(files, "cgroups.jsonl"))


def pack(root, tag, observer):
    require(tag in v3.WD2, "different installation protocol")
    _, options = v3.contract(tag, observer)
    out = panel.private_archive(root, tag, observer, panel.members(options), v3.SOURCES, v3.PACKAGES)
    out["transfer_sha256"] = v3.preparation(root, observer, tag)
    validate(out, tag, observer)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("public", type=Path)
    parser.add_argument("tags", nargs="+", choices=v3.WD2)
    args = parser.parse_args()
    data, _ = corpus.load(args.public)
    observer = data[corpus.OBSERVER]
    folder = args.public / "v3"
    folder.mkdir(exist_ok=True)
    for tag in args.tags:
        cp.publish(folder, tag, pack(args.campaign, tag, observer))


if __name__ == "__main__":
    main()
