"""Verify every generated overlap result and disclose all physical forecast errors."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from overlap_collect import FIXED
from overlap_graph import Layout, registration
from overlap_price import predict
from role_checks import one, records, require
from role_ledger import ORDERS, gross
from role_payload_plan import DIRECTORY, capacity
from role_release import LOADER, digest, read


def phases(entry, cache):
    events = {"open": []}
    current = events["open"]
    for line in entry["events"]:
        if line.startswith("probe_begin "):
            phase, = records([line])["probe_begin"]
            label = phase["repeat"]
            require(label not in events, "repeated phase")
            current = events[label] = []
        else:
            current.append(line)
    require(list(events) == ["open", 0, 1], "incomplete request pair")
    expected = [dict(bytes=gross(cache, k), directory=DIRECTORY, posting_header=168, slots=32)
                for k in ORDERS if gross(cache, k)]
    require(records(events["open"])["packed_pool"] == expected, "wrong pool geometry")
    replies = records(entry["samples"])
    require(set(replies) == {"sample"} and len(replies["sample"]) == 2, "incomplete worker replies")
    for j, reply in enumerate(replies["sample"]):
        require(reply["repeat"] == j, "reordered request")
        yield reply, records(events[j])


def accounting(events, cache, retained=0):
    charge = one(events, "packed_scratch")
    batch = one(events, "packed_batch")
    roles = one(events, "packed_roles")
    trace = one(events, "packed_overlap")
    require(not events["packed_split"] and not events["packed_intersection"], "unexpected execution path")
    require(int(charge is not None) == bool(roles) + bool(batch), "debit ambiguity")
    if trace == {"state": "empty"}:
        require(not charge and not events["packed_access"], "unnecessary direct work after exclusion")
        return dict(trace=trace, asked=0, packed=1)
    if not charge:
        return dict(trace=trace, asked=0, packed=0)
    if batch:
        require(0 < batch["words"] <= 1024 and batch["fixed"] == 4096 + 56 * batch["words"],
                "single batch cap")
        asked = max(batch["source"], batch["target"]) + batch["fixed"]
    else:
        asked = roles["source"] + roles["targets"]
    paid = int(asked + retained <= capacity(cache, "pos"))
    require(charge == dict(source="local" if paid else "declined", requested=asked), "reservation mismatch")
    return dict(trace=trace, asked=asked, packed=paid, single=bool(batch), details=batch or roles)


def observed(reply, events, expected, cache, query):
    require(reply["count"] == query["count"] and reply["digest"] == query["digest"], "wrong ordered result")
    paid = accounting(events, cache)
    packed, asked = paid["packed"], paid["asked"]
    require(reply["packed"] == packed and all(type(n) is int and n >= 0
            for k, n in reply.items() if k != "digest"), "invalid worker counters")
    pair, multi = one(events, "packed_filter"), one(events, "packed_multi")
    require(bool(pair) + bool(multi) == int(asked > 0 and packed), "unexpected kernel")
    if packed:
        require(not reply["seeks"] and not reply["probes"], "mixed fallback and direct output")
        if not asked:
            require(not reply["count"], "nonempty exclusion")
    else:
        require(reply["seeks"] and not events["packed_access"], "incomplete scalar fallback")

    def bag(rows):
        return Counter(tuple(sorted(row.items())) for row in rows)
    diff = {}
    def compare(key, wanted, value):
        if wanted != value:
            diff[key] = [wanted, value]
    for key in ("packed", "trace", "asked", "single", "details"):
        compare(key, expected.get(key), paid.get(key))
    for key in ("seeks", "probes"):
        compare(key, expected[key], reply[key])
    if multi:
        compare("rounds", expected["rounds"], multi["rounds"])
    actual = events["packed_access"]
    for label, rows in (("accesses", actual), ("reused", events["packed_boundary"])):
        if bag(expected[label]) != bag(rows):
            diff[label] = [expected[label], rows]
    payload = sum(r["payload_bytes"] for r in actual)
    require(reply["bytes"] >= payload and reply["reads"] >= reply["misses"], "impossible I/O")
    cold = 1 - reply["repeat"]
    for key, predicted in (("bytes", expected["payload"] + cold * expected["discovery"]),
                           ("reads", expected["calls"] + cold * expected["misses"]),
                           ("misses", cold * expected["misses"]), ("evictions", 0)):
        compare(key, predicted, reply[key])
    row = {k: v for k, v in reply.items() if k not in ("digest", "repeat")}
    row.update(asked=asked, paid=packed*asked, excluded=int(packed and not asked),
               declined=int(not packed and asked != 0), direct=payload, answers=1,
               frames=sum(r["frames"] for r in actual),
               masked=sum(r["mask_rows"] for r in actual), decoded=sum(r["decoded_rows"] for r in actual))
    return row, diff


def replay(study):
    plan, setup = study["registration"], study["setup"]
    require(plan == registration() and digest(plan) == FIXED, "registration drift")
    stamp, snapshot = setup["worker"], setup["snapshot"]
    require(re.fullmatch("[0-9a-f]{40}", stamp["revision"]) and
            re.fullmatch("[0-9a-f]{64}", stamp["sha256"]), "worker stamp")
    require(snapshot["graph"] == plan["graph"] and snapshot["triples"] == plan["triples"]
            and snapshot["loader"]["revision"] == LOADER, "graph stamp")
    graph = Layout(snapshot)
    cases = plan["queries"]
    costs = [predict(graph, cases[i]["names"], cache, arm) for i, cache, arm in plan["assignments"]]
    require(digest(costs) == plan["forecasts"], "forecast drift")
    statuses = Counter(item["status"] for item in study["samples"])
    require(study["complete"] == dict(outcomes=statuses, schedule=digest(plan["assignments"])), "completion drift")
    rows, failures, errors = {}, [], []
    for assignment, item, expected in zip(plan["assignments"], study["samples"], costs, strict=True):
        require(item["assignment"] == assignment, "wrong assignment")
        if item["status"] != "ok":
            failures.append([assignment, item["status"]])
            continue
        i, cache, arm = assignment
        try:
            for j, (reply, events) in enumerate(phases(item, cache)):
                key = (i, cache, arm, j)
                rows[key], diff = observed(reply, events, expected, cache, cases[i])
                if diff:
                    errors.append([key, diff])
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ValueError(f"{assignment} {error}") from error
    return rows, failures, errors


def summarize(study):
    rows, failures, errors = replay(study)
    changes, totals = [], {}
    for (i, cache, arm, repeat), row in rows.items():
        panel = "primary" if i < 12 else "transfer"
        phase = "cold" if not repeat else "repeat"
        group = totals.setdefault(f"{panel}-{cache}-{arm}-{phase}", Counter())
        group.update(row)
        for base in ("cursor", "off"):
            if arm == "cursor" or arm == base or (i, cache, base, repeat) not in rows:
                continue
            other = rows[i, cache, base, repeat]
            changed = {}
            for k in ("bytes", "reads", "direct", "seeks", "probes", "asked", "paid", "packed"):
                delta = row[k] - other[k]
                suffix = "down" if delta < 0 else "up" if delta > 0 else "same"
                group[f"{base}_{k}_{suffix}"] += 1
                if delta:
                    changed[k] = delta
            if changed:
                changes.append([i, cache, arm, repeat, base, changed])
    return dict(failures=failures, predictions=errors, totals=totals, changes=changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(read(args.receipt)), sort_keys=True, indent=2))
