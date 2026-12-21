"""Replay generated workspace trials and cache transfers without a graph or network."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

from role_archive import unique
from role_checks import charge, one, records, require
from role_ledger import Ledger


REVISION = "cf750de224ce0d6e8a247a8ba2ee5eea54ba96da"
LOADER = "6970eab1b94a4c56be38da709698a2d6f0930c3f"
REGISTERED = "5ff4d9fd67f8391c42b95394e2f117bb39467ff2e1b4f053c40dc89ad5bf5967"
BOUNDARY = "e127656ebdad6c43c89cbd6797da4238ad570e29a19186e9088b580790c862c8"
FILES = "f90625296a284881ef2f03b5c3a13e30d406371087d44406dc231ab349f0d689"
DOMAINS = {
    "all": range(8193), "even": range(0, 8193, 2), "odd": range(1, 8193, 2),
    "short": range(31), "minimum": range(32), "rare": range(0, 8192, 32),
    "near": range(512), "edge": range(8192), "last": range(7681, 8193),
    "reverse": range(0, 8192, 32), "upper": range(8193, 8225),
}


def digest(obj):
    return sha256((json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()).hexdigest()


def question(spec):
    ranges = [DOMAINS[k] for k in spec["terms"]]
    live = [i for i in range(8225) if all(i in domain for domain in ranges)]
    # Two independent OPTIONAL variables. An empty arm has one unbound witness.
    answer = sum((1, 1, 4, 9)[i % 4] for i in live)
    require((spec["live"], spec["answer"]) == (len(live), answer), "wrong optional oracle")
    term = dict(type="literal", value=str(answer), datatype="http://www.w3.org/2001/XMLSchema#integer")
    expected = dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=term)]))
    return [len(domain) for domain in ranges], len(live), expected


def check(row, spec, oracle):
    sizes, live, expected = oracle
    cache, policy, variant = row["arm"].split("-")
    reply = row["reply"]
    require(row["query"] == spec["query"], "query hash")
    if reply["status"] != "ok" or row["shutdown"] != "complete":
        return dict(status=reply["status"] if reply["status"] != "ok" else "shutdown_failed")
    require(reply == dict(status="ok", id_rows=1, document=expected), "wrong typed bag")
    events = records(row["events"])
    plan = one(events, "plan_trace")
    require(plan and plan["strategy"] == "optional-mass" and plan["outcome"] == "accepted"
            and plan["live"] == live and plan["root_requests"] == 1
            and plan["root_lists"] == len(sizes) and plan["root_declines"] in (0, 1),
            "wrong logical plan")
    admitted = not plan["root_declines"]
    require(plan["root_keys"] == live * admitted, "packed callback count")
    decision, = row["decisions"]
    require(decision["shape"] == "intersection" and decision["operator"] == "Packed"
            and decision["reason"] == "Forced" and decision["outcome"] == ("Accepted" if admitted else "Declined")
            and decision["arms"] == len(sizes) and decision["exact_inputs"]
            and decision["inputs"] == [min(sizes), max(sizes)], "planner evidence")
    budget, = row["budgets"]
    require(budget["limit_bytes"] == 128 << 20 and not budget["saturated"]
            and budget["reserved_bytes"] == budget["unwound_bytes"] == budget["refusals"] == 0
            and all(budget[k] == 0 for k in ("cleanup_failures", "live_spill_bytes",
                                               "aborted_spill_bytes", "refused_bytes"))
            and budget["peak_reserved_bytes"] <= budget["admitted_bytes"] <= budget["limit_bytes"],
            "invalid query accounting")
    active = Ledger(events, int(cache)).replay(events, policy, variant, spec["terms"],
                                              admitted, plan["root_keys"])
    physical = charge(events, policy, variant, admitted, active, sizes)
    return dict(status="ok", admitted=int(admitted), empty=int(admitted and live == 0),
                probes=plan["seeks"] + plan["counts"], query=budget["peak_reserved_bytes"],
                spill=budget["peak_spill_bytes"], **physical, **active)


def replay(data):
    reg, setup = data["registration"], data["setup"]
    require(digest(reg) in (REGISTERED, BOUNDARY) and setup["worker"]["revision"] == REVISION,
            "unregistered inputs or worker")
    snapshot = setup["snapshot"]
    require(snapshot["graph"] == reg["graph"] and snapshot["loader"]["revision"] == LOADER
            and snapshot["triples"] == 38497 and digest(snapshot["files"]) == FILES,
            "store provenance")
    order = [(r["i"], r["arm"]) for r in data["samples"]]
    require(len(order) == reg["attempts"] and digest(order) == reg["schedule"], "missing or reordered test")
    statuses = Counter(r["reply"]["status"] for r in data["samples"])
    require(data["complete"] == dict(outcomes=statuses, schedule=reg["schedule"]), "outcomes")
    oracles = [question(spec) for spec in reg["queries"]]
    rows = {}
    for item in data["samples"]:
        i, arm = item["i"], item["arm"]
        try:
            result = check(item, reg["queries"][i], oracles[i])
        except (ValueError, KeyError, TypeError, IndexError) as error:
            raise ValueError(f"case {i} {arm} {error}") from error
        require((i, arm) not in rows, "duplicate attempt")
        rows[i, arm] = result
    return rows


def summarize(rows, baseline=None):
    totals = {}
    failures, differences = [], []
    sums = ("admitted", "empty", "guard", "local", "probes", "payload", "frames", "decoded", "masks",
            "callbacks", "callback_sum", "target_input", "charged", "scratch", "rollback", "refused")
    peaks = ("peak", "callback_peak", "query", "spill", "final", "split")
    for (i, arm), row in rows.items():
        if row["status"] != "ok":
            failures.append([i, arm, row["status"]])
            continue
        summary = totals.setdefault(arm, Counter())
        summary["answers"] += 1
        summary["route_" + row["route"]] += 1
        summary.update({k: row[k] for k in sums})
        summary["split_calls"] += int(row["split"] > 0)
        for field in peaks:
            summary["max_" + field] = max(summary["max_" + field], row[field])
        envelope = row["peak"] + row["directory"] + row["query"]
        summary["envelope"] = max(summary["envelope"], envelope)
        mb, policy, variant = arm.split("-")
        if variant == "fixed" and baseline is None:
            continue
        for base in dict.fromkeys((f"{mb}-{policy}-fixed", f"256-{policy}-fixed")):
            before = (rows if baseline is None else baseline).get((i, base))
            if not before or before["status"] != "ok":
                continue
            fields = ("probes", "payload", "frames", "decoded", "masks", "admitted", "peak", "callback_peak")
            delta = {k: row[k] - before[k] for k in fields if row[k] != before[k]}
            if delta:
                differences.append([i, arm, base, delta])
    return dict(totals=totals, failures=failures, differences=differences)


def read(path):
    with gzip.open(path) as source:
        raw = source.read((16 << 20) + 1)
    require(len(raw) <= 16 << 20, "oversize evidence")
    return json.loads(raw, object_pairs_hook=unique)


def verify(path, transfer=None):
    ordinary = read(path)
    require(digest(ordinary["registration"]) == REGISTERED, "wrong primary panel")
    baseline = replay(ordinary)
    result = dict(ordinary=summarize(baseline))
    if transfer is None:
        return result
    second = read(transfer)
    require(digest(second["registration"]) == BOUNDARY, "wrong transfer panel")
    require(ordinary["setup"] == second["setup"], "different binaries or regenerated graph")
    rows = replay(second)
    tested = summarize(rows, baseline)
    tested["prediction_errors"] = []
    tested["repeat_differences"] = []
    original = {(r["i"], r["arm"]): r for r in ordinary["samples"]}
    for item, prediction in zip(second["samples"], second["registration"]["prediction"], strict=True):
        key = (item["i"], item["arm"])
        if key in original and item != original[key]:
            tested["repeat_differences"].append(key)
        row = rows[key]
        if row["status"] != "ok":
            continue
        actual = dict(guard=row["guard"], requested=row["scratch"], rollback=row["rollback"],
                      parts=row["split"], route=row["route"])
        if actual != prediction:
            tested["prediction_errors"].append([key, prediction, actual])
    result["boundary"] = tested
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("transfer", nargs="?", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.transfer), sort_keys=True, indent=2))
