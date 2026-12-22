"""Replay the registered native grant experiment using only frozen logical counters."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from budget_collect import SEAL
from budget_plan import CASES, NET, plan
from role_checks import one, records, require
from role_release import digest, read


REVISION = "218754f8e36e7cb6860a709d6e4b44d979dd0f26"
STAGES = ("discovery", "direct", "fallback")
POOL = dict(bytes=589824, directory=776, posting_header=168, slots=32)


def oracle(registration):
    """Invert each target progression and displacement for every source ID."""
    for name, size, shift in CASES:
        info = registration["cases"][name]
        ids = range(1, 1 + size * (16 << shift), 16 << shift)
        count, rows = 0, sha256()
        for item in ids:
            rank, offset = divmod(item-1, 1 << shift)
            if rank >= size*17 or offset != int(name == "empty"):
                continue
            if name == "three" and (rank >= size*18 or offset != int(rank % 48 == 16)):
                continue
            count += 1
            rows.update(item.to_bytes(8, "little"))
        require((count, rows.hexdigest()) == (info["count"], info["digest"]), "oracle discrepancy")


def partition(trace):
    pending, calls, current = [], [], []
    for line in trace:
        if line.startswith("budget_begin "):
            require(not current, "overlapping calls")
            current.append(line)
        elif line.startswith("budget_reply "):
            require(current, "unmatched reply")
            current.append(line)
            calls.append(records(current))
            current = []
        elif current:
            current.append(line)
        else:
            pending.append(line)
    require(not current, "missing reply")
    setup = records(pending)
    require(set(setup) == {"budget_file", "packed_pool"}, "unexpected configuration")
    return setup, calls


def order(study):
    for name in study["ordinal"]:
        for i, held in enumerate(study["pressures"]):
            for repeat in range(study["repeats"]):
                yield name, i, held, repeat


def case_files(setup, study):
    files = setup["budget_file"]
    lanes = [(name, i) for name in study["ordinal"] for i, _ in enumerate(study["cases"][name]["lanes"])]
    require(setup["packed_pool"] == [POOL]*len(lanes), "unexpected packed ownership")
    require([(row["name"], row["lane"]) for row in files] == lanes, "file order")
    widths = {}
    for row in files:
        frames = row["frames"]
        require(256*frames == row["count"] and frames > 0 and row["payload"] % frames == 0
                and re.fullmatch("[0-9a-f]{64}", row["identity"]), "index metadata")
        widths[row["name"], row["lane"]] = dict(
            rows=row["count"], frames=frames, width=row["payload"]//frames)
    return widths


def io_stages(events, widths):
    rows = events["budget_io"]
    require([(r["stage"], r["lane"]) for r in rows] ==
            [(name, lane) for name in STAGES for lane in range(len(widths))], "stage coverage")
    total = Counter()
    for row in rows:
        stage, lane = row["stage"], row["lane"]
        require(row["reads"] * widths[lane]["width"] <= row["bytes"]
                and not row["bytes"] % widths[lane]["width"]
                and bool(row["bytes"]) == bool(row["reads"]), "whole frame reads")
        for metric in ("reads", "bytes"):
            total[metric] += row[metric]
            total[stage + "_" + metric] += row[metric]
            if stage == "direct":
                total[("source_" if lane == 0 else "target_") + metric] += row[metric]
        total["cache_hits"] += row["hits"]
        total["cache_misses"] += row["misses"]
        total["cache_evicted"] += row["evicted"]
    access = events["packed_access"]
    for item in access:
        require(item["frame_rows"] == 256*item["frames"] == item["mask_rows"]
                and item["matched_rows"] <= item["frame_rows"]
                and all(item[k] == 0 for k in ("shared_frames", "lane_rows", "gap_frames",
                                               "donor_rows", "decoded_rows", "references")),
                "mask-only frame coverage")
    total["masked_frames"] = sum(item["frames"] for item in access)
    payload = sum(item["payload_bytes"] for item in access)
    require(total["direct_bytes"] == payload, "direct payload vs physical")
    return total


def receipt(arm, events, credit):
    reply = one(events, "budget_reply")
    scratch, split = one(events, "packed_scratch"), one(events, "packed_split")
    packed, local, borrowed = reply["packed"], reply["local"], reply["borrowed"]
    paid = local + borrowed
    require(0 <= local <= credit and 0 <= borrowed <= NET, "pool overdraw")
    require(bool(scratch) == (arm != "cursor"), "no reservation event")
    require(int(bool(paid)) == packed, "credit vs execution")
    if scratch:
        kind = ("split" if local else "borrowed") if borrowed else ("local" if paid else "declined")
        require(scratch["source"] == kind and (not paid or paid == scratch["requested"]),
                "reservation provenance")
    if local and borrowed:
        require(split == dict(requested=paid, charged=paid, parts=2, rollback=0,
                              owner=local, borrowed=borrowed), "split")
    else:
        require(split is None, "unexpected split")
    return reply


def observe(study, arm, slot, events, widths, errors):
    name, i, held, repeat = slot
    info = study["cases"][name]
    prediction = study["expected"][arm][name][i]
    credit = prediction["credit"]
    prelude = dict(name=name, credit=credit, held=(held or 0) << 10, repeat=repeat)
    require(one(events, "budget_begin") == prelude, "call order")
    reply = receipt(arm, events, credit)
    row = io_stages(events, widths)
    packed, expected = reply["packed"], prediction["packed"]
    rows = info["lanes"][0]["rows"]
    require(reply["count"] == info["count"] and reply["digest"] == info["digest"], "answer mismatch")
    require(reply["seeks"] == (1-packed)*(rows+1)
            and reply["probes"] == (1-packed)*rows*(len(widths)-1), "scalar coverage")
    require((packed or not row["direct_reads"]) and (not packed or not row["fallback_reads"]),
            "mixed fallback")
    pair, multi = one(events, "packed_filter"), one(events, "packed_multi")
    if packed:
        require((len(widths) == 2 and pair and not multi and pair["mode"] == "fence")
                or (len(widths) == 3 and multi and not pair and multi["policy"] == "window"), "dispatch")
        require((pair or multi)["input_rows"] == rows, "input cardinality")
    else:
        require(not pair and not multi, "filter before fallback")
    row.update({k: reply[k] for k in ("packed", "seeks", "probes", "local", "borrowed")})
    row.update(calls=1, declined=int(not packed and arm != "cursor"), scalar=int(not packed),
               empty=int(packed and not info["count"]), peer=int(bool(reply["borrowed"])),
               credits=reply["local"]+reply["borrowed"])
    floor = one(events, "packed_read_floor")
    ask = info["ask"]
    proposed = dict(packed=expected, local=prediction["local"], borrowed=prediction["borrowed"],
                    source_reads=prediction["grouped_calls"], source_bytes=info["source_bytes"]*expected)
    target = None
    if prediction["active"]:
        target = dict(requested=ask, minimum=prediction["minimum"], ceiling=info["cap"],
                      floor=6171 if arm == "frame" else int(arm), charged=prediction["local"],
                      cap=prediction["cap"])
    roles, batch = one(events, "packed_roles"), one(events, "packed_batch")
    if arm != "cursor" and not floor:
        if info["single"]:
            require(batch and not roles and batch["words"] == rows, "single-batch role")
            billed = max(batch["source"], batch["target"]) + batch["fixed"]
        else:
            require(roles and not batch, "rolling role")
            billed = roles["source"] + roles["targets"]
        require(billed == one(events, "packed_scratch")["requested"], "billed role sum")
    elif floor:
        require(not roles and not batch and floor["charged"] == row["local"], "floor authority")
        require((not packed and not floor["cap"] and credit < floor["minimum"])
                or (packed and floor["requested"] - floor["charged"] == floor["ceiling"] - floor["cap"]
                    and floor["minimum"] <= floor["charged"] <= floor["requested"]), "grant cap")
    observed = {key: row[key] for key in proposed}
    if observed != proposed or floor != target:
        errors.append(dict(arm=arm, slot=slot, observed=observed, proposal=proposed, floor=floor, target=target))
    return row


def experiment(data):
    study, runs, worker = data["registration"], data["results"], data["worker"]
    require(digest(study) == digest(plan()) == SEAL, "registration")
    require(worker["revision"] == REVISION and re.fullmatch("[0-9a-f]{64}", worker["sha256"]),
            "worker identity")
    require([r["arm"] for r in runs] == list(study["arms"]), "worker order")
    require(Counter(row["status"] for row in runs) == data["outcomes"], "outcome summary")
    oracle(study)
    keys = list(order(study))
    failures, errors, traces, rows = [], [], {}, {}
    files = None
    for run in runs:
        arm = run["arm"]
        if run["status"] != "ok":
            failures.append({k: v for k, v in run.items() if k != "events"})
            continue
        setup, trace = partition(run["events"])
        dimensions = case_files(setup, study)
        if files is None:
            files = setup
            for (name, lane), layout in dimensions.items():
                proposed = study["cases"][name]["lanes"][lane]
                if layout != proposed:
                    errors.append(dict(name=name, lane=lane, observed=layout, proposal=proposed))
        require(files == setup, "different input files")
        require(len(trace) == len(keys), "call count")
        traces[arm] = run["events"]
        rows[arm] = {}
        for slot, events in zip(keys, trace, strict=True):
            widths = [d for (name, _), d in dimensions.items() if name == slot[0]]
            try:
                rows[arm][slot] = observe(study, arm, slot, events, widths, errors)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"call {arm} {slot} {exc}") from exc
    controls = {}
    for base, treatment in (("split", "split_frame"), ("off", "262144")):
        if base in traces and treatment in traces:
            remove = {"packed_read_floor", "packed_roles"} if base == "off" else set()
            def comparable(label):
                return [line for line in traces[label] if line.split()[0] not in remove]
            controls[treatment] = comparable(treatment) == comparable(base)
    return rows, dict(status=data["outcomes"], failures=failures, forecast_errors=errors,
                      controls=controls, inputs=digest(files))


def totals(items):
    result = Counter()
    peaks = dict(local_peak=0, borrowed_peak=0, paid_peak=0)
    for row in items:
        result.update(row)
        peaks["local_peak"] = max(peaks["local_peak"], row["local"])
        peaks["borrowed_peak"] = max(peaks["borrowed_peak"], row["borrowed"])
        peaks["paid_peak"] = max(peaks["paid_peak"], row["credits"])
    return dict(result, **peaks)


def contrast(left, right, slots):
    result = {}
    for key in ("reads", "bytes", "seeks", "probes", "credits", "source_reads", "target_reads"):
        series = [left[slot][key]-right[slot][key] for slot in slots]
        if not series:
            continue
        result[key] = dict(lower=sum(d < 0 for d in series), higher=sum(d > 0 for d in series),
                           equal=series.count(0), total=sum(series), best=min(series), worst=max(series))
    return result


def envelope(options):
    """Exact inclusive integer prices where an arm minimizes bytes + c * grouped reads."""
    eligible = {}
    for label, row in options.items():
        lower, upper = 0, None
        for other in options.values():
            slope = row["reads"] - other["reads"]
            allowance = other["bytes"] - row["bytes"]
            if slope < 0:
                lower = max(lower, -((-allowance)//slope))
            elif slope > 0:
                cap = allowance//slope
                upper = cap if upper is None else min(upper, cap)
            elif allowance < 0:
                upper = -1
        if upper is None or lower <= upper:
            eligible[label] = [lower, upper]
    return eligible


def replay(data):
    rows, summary = experiment(data)
    summary["arms"] = {arm: totals(runs.values()) for arm, runs in rows.items()}
    summary["pressures"] = {arm: {str(k) if k is not None else "anchor":
                            totals(row for slot, row in runs.items() if slot[2] == k)
                            for k in data["registration"]["pressures"]}
                            for arm, runs in rows.items()}
    summary["contrasts"] = contrasts = {}
    summary["replacement"] = []
    prices = {}
    if not summary["failures"]:
        for term, tag in ((None, "paired"), (0, "first"), (1, "repeat")):
            cells = {arm: totals(row for k, row in runs.items() if term is None or k[-1] == term)
                     for arm, runs in rows.items()}
            local = {a: row for a, row in cells.items() if not row["borrowed"]}
            prices[tag] = dict(local=envelope(local), all=envelope(cells))
    summary["prices"] = prices
    for a, b in (("off", "cursor"), ("frame", "off"), ("frame", "split"),
                 ("frame", "cursor"), ("split", "cursor")):
        if a not in rows or b not in rows:
            continue
        left, right = rows[a], rows[b]
        keys = list(left)
        slices = dict(all=keys, first=[k for k in keys if k[-1] == 0],
                      repeat=[k for k in keys if k[-1] == 1],
                      shared=[k for k in keys if left[k]["packed"] and right[k]["packed"]],
                      changed=[k for k in keys if left[k]["packed"] != right[k]["packed"]])
        contrasts[a+"-"+b] = {group: contrast(left, right, slots) for group, slots in slices.items()}
        if a != "frame" or b != "cursor":
            continue
        for name in data["registration"]["ordinal"]:
            first = [k for k in keys if k[0] == name and k[-1] == 0 and left[k]["packed"]]
            second = [k for k in keys if k[0] == name and k[-1] == 1 and left[k]["packed"]]
            summary["replacement"].append(dict(
                case=name, first=contrast(left, right, first), repeat=contrast(left, right, second),
                initial_seen=sum(left[k]["discovery_bytes"] for k in first),
                repeat_zero=sum(right[k]["reads"] == 0 for k in second)))
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    print(json.dumps(replay(read(cli.parse_args().archive)), indent=2, sort_keys=True))
