"""Verify typed results, transactions and read receipts independently of the registered predictions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from role_checks import one, records, require
from role_payload_account import Pair
from role_payload_collect import plan
from role_payload_io import read_work
from role_payload_plan import Layout, WORKER, forecast
from role_release import LOADER, digest, question, read


def options(arm):
    flags = dict(RAYON_NUM_THREADS="1", TL_OPTIONAL_MASS="joined", TL_OPTIONAL_ROOTS="packed",
                 TRIPLELIGHT_TRACE_PLAN="1", TRIPLELIGHT_TRACE_BLOCK_CACHE="1",
                 TL_REPR_INTERSECT="cursor" if arm.policy == "cursor" else "packed",
                 TL_PACKED_TAIL="full", TL_PACKED_LAYOUT="adaptive", TL_PACKED_SOURCE="all",
                 TL_PACKED_TRACE="1", TL_REPR_LOG="decisions", TL_PACKED_LEDGER="serial",
                 TL_PACKED_SCRATCH="roles")
    if arm.owners:
        flags["TL_PACKED_GUARD"] = "owners"
    if arm.span:
        flags["TL_PACKED_TARGET_LIMIT"] = "span"
    if arm.boundary != "raw":
        flags["TL_PACKED_BOUNDARY"] = arm.boundary
    if arm.policy == "hybrid":
        flags.update(TL_PACKED_MULTI="adaptive", TL_PACKED_FILTER="hybrid")
    if arm.policy == "fence":
        flags.update(TL_PACKED_TAIL="stream", TL_PACKED_MULTI="window", TL_PACKED_FILTER="fence")
    return dict(cache=arm.cache, timeout=3, grace=2, startup=60, memory=128,
                max_rows=500000, max_bytes=64 << 20, flags=flags)


def validate_options(item, arm, spec):
    require(item["arm"] == arm.label() and item["options"] == options(arm), "control drift")
    require(item["query"] == spec["query"] and len(item["samples"]) == 2, "query drift")
    if all(sample["reply"]["status"] == "ok" for sample in item["samples"]):
        require(len(item["budgets"]) == len(item["decisions"]) == 2, "incomplete worker logs")


def validate_query(item, j, planned, arm, oracle):
    sizes, live, expected = oracle
    require(item["starts"] == 1 and item["shutdown"] == "complete" and "failure_digest" not in item,
            "worker lifecycle")
    require(item["samples"][j]["reply"] == dict(status="ok", id_rows=1, start=1, document=expected),
            "typed COUNT mismatch")
    require(planned and planned["strategy"] == "optional-mass" and planned["outcome"] == "accepted"
            and planned["live"] == live and planned["joined"] == 1 and planned["root_requests"] == 1
            and planned["root_declines"] in (0, 1) and planned["root_lists"] == len(sizes),
            "wrong source")
    accepted = planned["root_declines"] == 0
    require(planned["root_keys"] == live * accepted, "callback count")
    decision = item["decisions"][j]
    cursor = arm.policy == "cursor"
    outcome = "Planned" if cursor else "Accepted" if accepted else "Declined"
    require(decision["operator"] == ("Cursor" if cursor else "Packed")
            and decision["outcome"] == outcome and decision["reason"] == "Forced"
            and decision["shape"] == "intersection" and decision["arms"] == len(sizes)
            and decision["exact_inputs"] and decision["inputs"] == [min(sizes), max(sizes)],
            "intersection decision")
    budget = item["budgets"][j]
    require(budget["request"] == j + 1 and budget["limit_bytes"] == 128 << 20
            and not budget["saturated"] and not any(budget[k] for k in (
                "refusals", "reserved_bytes", "unwound_bytes", "cleanup_failures", "live_spill_bytes",
                "aborted_spill_bytes", "refused_bytes"))
            and 0 <= budget["peak_reserved_bytes"] <= budget["admitted_bytes"] <= budget["limit_bytes"]
            and 0 <= budget["peak_spill_bytes"] <= budget["spill_bytes"], "budget residual")
    return dict(accepted=int(accepted), empty=int(accepted and live == 0),
                probes=planned["base_probes"], all_probes=planned["seeks"] + planned["counts"],
                query=budget["peak_reserved_bytes"], spill=budget["peak_spill_bytes"])


def errors(prior, actual, prices):
    differences = {}
    for field in ("route", "owner", "wanted", "skipped", "probes"):
        if prior[field] != actual[field]:
            differences[field] = [prior[field], actual[field]]
    for order in ("spo", "pos"):
        for key in ("bytes", "misses", "reads", "packed", "frames"):
            interval = [prior[bound][order][key] for bound in ("low", "high")]
            observed = prices[order][key]
            if not interval[0] <= observed <= interval[1]:
                differences[order + "_" + key] = [interval, observed]
    return differences


def replay(data):
    reg, setup = data["registration"], data["setup"]
    locked, controls = plan(reg["panel"])
    require(reg == locked, "changed registration")
    snapshot = setup["snapshot"]
    graph = Layout(snapshot)
    require(setup["worker"]["revision"] == WORKER and snapshot["loader"]["revision"] == LOADER
            and re.fullmatch("[0-9a-f]{64}", setup["worker"]["sha256"])
            and snapshot["graph"] == reg["graph"], "conflicting executable or graph")
    observed = [(row["i"], row["arm"], j) for row in data["pairs"] for j in range(2)]
    require(digest(observed) == reg["schedule"] and len(set(observed)) == len(observed) == reg["attempts"],
            "missing or repeated attempt")
    outcomes = Counter(s["reply"]["status"] for row in data["pairs"] for s in row["samples"])
    require(data["complete"] == dict(outcomes=outcomes, schedule=reg["schedule"]), "outcome count")
    rows, mismatches = {}, []
    arms = {arm.label(): arm for arm in controls}
    oracles = list(map(question, reg["queries"]))
    for item in data["pairs"]:
        i, mode = item["i"], item["arm"]
        arm, spec = arms[mode], reg["queries"][i]
        validate_options(item, arm, spec)
        sides = [graph.prefixes[k] for k in spec["terms"]]
        balances = Pair(graph, sides, arm)
        for j, sample in enumerate(item["samples"]):
            key = (i, mode, j)
            if sample["reply"]["status"] != "ok":
                rows[key] = dict(status=sample["reply"]["status"])
                continue
            try:
                events = records(sample["events"])
                planned = one(events, "plan_trace")
                reply = validate_query(item, j, planned, arm, oracles[i])
                account = balances.replay(events, planned, j)
                prices, work = read_work(graph, sides, arm.boundary, account["route"], sample["events"], events)
                row = dict(status="ok", **reply, **account, **work)
                row["envelope"] = row["peak"] + row["directory"] + row["query"]
                rows[key] = row
                delta = errors(forecast(graph, sides, arm, j), row, prices)
                if delta:
                    mismatches.append([key, delta])
            except (KeyError, IndexError, TypeError, ValueError) as error:
                raise ValueError(f"case {key} {error}") from error
    return rows, mismatches


def summarize(data):
    rows, prediction_errors = replay(data)
    failures, changes, totals = [], [], {}
    for (i, mode, j), row in rows.items():
        if row["status"] != "ok":
            failures.append([i, mode, j, row["status"]])
            continue
        group = mode + ("-warm" if j else "-cold")
        aggregate = totals.setdefault(group, Counter())
        aggregate["answers"] += 1
        aggregate["route_" + row["route"]] += 1
        for field, value in row.items():
            if field in ("peak", "callback_peak", "query", "spill", "initial", "final", "directory", "envelope"):
                aggregate["max_" + field] = max(aggregate["max_" + field], value)
            elif field not in ("owner", "status", "route"):
                aggregate[field] += value
        control = mode.split("-")[0] + "-cursor-raw"
        if mode == control or rows[i, control, j]["status"] != "ok":
            continue
        before = rows[i, control, j]
        delta = {}
        for key in ("bytes", "reads", "probes", "all_bytes", "all_reads", "envelope"):
            d = row[key] - before[key]
            tag = "win" if d < 0 else "loss" if d > 0 else "tie"
            aggregate[key + "_" + tag] += 1
            if d:
                delta[key] = d
        if delta:
            changes.append([i, mode, j, row["route"], delta])
    return dict(failures=failures, predictions=prediction_errors, totals=totals, changes=changes)


def observations(data, host):
    require(host["schedule"] == data["registration"]["schedule"] and host["logical"] == digest(data),
            "mismatched host logs")
    totals = {}
    for pair, observations in zip(data["pairs"], host["observations"], strict=True):
        require(len(observations) == 2, "missing process observations")
        for j, obs in enumerate(observations):
            stats = totals.setdefault(pair["arm"] + ("-warm" if j else "-cold"), Counter())
            if obs["before"] is None or obs["after"] is None:
                stats["missing_endpoint"] += 1
            else:
                stats["observed"] += 1
                for name, a, b in zip(("cpu_ns", "disk_read", "pageins"), obs["before"], obs["after"], strict=True):
                    require(type(a) is int and type(b) is int and 0 <= a <= b, "non-monotonic process counter")
                    stats[name] += b - a
            for value in obs["samples"]:
                if value is None:
                    stats["missed_samples"] += 1
                    continue
                stats["samples"] += 1
                for key, amount in zip(("rss", "footprint"), value, strict=True):
                    require(type(amount) is int and amount >= 0, "invalid process sample")
                    stats[key] = max(stats[key], amount)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--host", type=Path)
    args = parser.parse_args()
    study = read(args.archive)
    result = summarize(study)
    if args.host:
        result["host"] = observations(study, read(args.host))
    print(json.dumps(result, sort_keys=True, indent=2))
