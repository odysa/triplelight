"""Verify one-batch prepayment separately from observed requested allocation bytes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from batch_collect import FIXED
from batch_graph import DIRECTORY, PHASES, extents, forecast, registration
import batch_io
from role_checks import one, records, require
from role_ledger import ORDERS, gross
from role_release import LOADER, digest, read


def split(lines):
    buckets = {"open": []}
    current = buckets["open"]
    for line in lines:
        if line.startswith("probe_begin "):
            tag, = records([line])["probe_begin"]
            name = tag["mode"]
            require(name not in buckets, "duplicate phase")
            current = buckets[name] = []
        else:
            current.append(line)
    require(tuple(buckets) == ("open", *PHASES), "missing phase")
    return {key: records(values) for key, values in buckets.items()}


def validate(row, phase, events, model):
    require(row["mode"] == phase and row["accepted"] == int(model["accepted"])
            and row["count"] == model["returned"], "admission or count")
    callbacks = model["returned"] if phase in ("stream", "collect") else 0
    require(row["callbacks"] == callbacks and row["requested"] >= row["peak"] >= row["callback_peak"]
            and row["peak"] >= row["output"] and int(row["end"]) - int(row["final"]) == row["output"],
            "inconsistent allocation sample")
    require(row["output"] >= (8 * callbacks if phase == "collect" else 0)
            and bool(row["output"]) == (phase == "collect" and callbacks != 0), "materialization")
    request = one(events, "packed_scratch")
    single, rolling = one(events, "packed_batch"), one(events, "packed_roles")
    if model["single"]:
        require(not rolling and single == dict(words=model["n"], source=model["source"],
                target=model["target"], fixed=model["fixed"]), "wrong phase cap")
    elif model["eligible"]:
        require(not single and rolling == dict(source=model["source"],
                targets=model["target"] + model["fixed"]), "wrong rolling cap")
    else:
        require(not single and not rolling, "unrequested cap")
    if model["eligible"]:
        require(request == dict(source="local" if model["accepted"] else "declined",
                                requested=model["debit"]), "wrong credit")
    else:
        require(not request, "unexpected scratch")
    kernel = one(events, "packed_filter") or one(events, "packed_multi")
    require(bool(kernel) == model["accepted"] and not events["packed_split"], "unexpected execution")
    if kernel and model["single"]:
        require(kernel.get("rounds", 1) == 1, "multiple delayed rounds")
    return dict(allocated=row["requested"], peak=row["peak"], output=row["output"],
                callback=row["callback_peak"], end=int(row["end"]), final=int(row["final"]),
                admitted=row["accepted"], requested=model["debit"], prepaid=model["debit"] * row["accepted"],
                callbacks=callbacks, payload=sum(x["payload_bytes"] for x in events["packed_access"]))


def replay(study):
    fixed = study["registration"]
    require(digest(fixed) == digest(registration()) == FIXED, "registration mismatch")
    snapshot = study["setup"]["snapshot"]
    require(snapshot["graph"] == fixed["graph"] and snapshot["triples"] == fixed["triples"]
            and snapshot["loader"]["revision"] == LOADER, "wrong graph")
    worker = study["setup"]["worker"]
    require(re.fullmatch("[0-9a-f]{40}", worker["revision"]) and re.fullmatch("[0-9a-f]{64}", worker["sha256"]),
            "invalid revision stamp")
    sizes, prefixes, frame_bytes = extents(snapshot)
    totals = Counter(row["status"] for row in study["samples"])
    require(study["complete"] == dict(outcomes=totals, schedule=fixed["schedule"]), "completion mismatch")
    results, failed = {}, []
    for assignment, entry in zip(fixed["assignment"], study["samples"], strict=True):
        require(assignment == entry["assignment"], "schedule")
        if entry["status"] != "ok":
            failed.append([assignment, entry["status"]])
            continue
        cache, n, case, policy = assignment
        model = dict(n=n, **forecast(cache, n, case, policy, sizes))
        work = [batch_io.physical(side, ranks, frame_bytes)
                for side, ranks in batch_io.projections(prefixes, n, case, model["single"])] if model["accepted"] else []
        logs = split(entry["events"])
        pools = [dict(bytes=gross(cache, k), directory=DIRECTORY, posting_header=168, slots=32)
                 for k in ORDERS if gross(cache, k)]
        require(logs["open"]["packed_pool"] == pools, "pool geometry")
        probes = records(entry["samples"])
        require(set(probes) == {"probe"}, "invalid worker output")
        for phase, row in zip(PHASES, probes["probe"], strict=True):
            try:
                results[cache, n, case, policy, phase] = validate(row, phase, logs[phase], model)
                batch_io.check(logs[phase], work)
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError(f"{assignment} {phase} {error}") from error
    return results, failed, sizes


def report(study):
    rows, failed, sizes = replay(study)
    groups, changed = {}, []
    for (cache, n, case, policy, phase), row in rows.items():
        if policy != "single" or (cache, n, case, "roles", phase) not in rows:
            continue
        before = rows[cache, n, case, "roles", phase]
        kind = "both" if row["admitted"] and before["admitted"] else (
            "additional" if row["admitted"] else "lost" if before["admitted"] else "neither")
        group = groups.setdefault(f"{cache}-{phase}-{kind}", Counter())
        group["pairs"] += 1
        delta = {}
        for key, value in row.items():
            d = value - before[key]
            group[f"before_{key}"] += before[key]
            group[f"after_{key}"] += value
            group[f'{key}_{"up" if d > 0 else "down" if d < 0 else "same"}'] += 1
            if d:
                delta[key] = d
        if delta:
            changed.append([cache, n, case, phase, kind, delta])
    return dict(extents=sizes, failures=failed, totals=groups, changes=changed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(read(args.receipt)), sort_keys=True, indent=2))
