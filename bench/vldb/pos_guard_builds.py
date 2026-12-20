#!/usr/bin/env python3
"""Recheck guarded POS choices, store fingerprints, scan traffic and typed answers."""

import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
from statistics import median

if __package__:
    from .pos_cap_replay import SCANS, SUITES, verified_builds
    from .pos_guard import extend, load_endpoints
    from .pos_guard_replay import TAGS, audit
    from .pos_pareto import dynamic, load
    from .pos_query_summary import receipts, summarize
    from .verify_frames import check
else:
    from pos_cap_replay import SCANS, SUITES, verified_builds
    from pos_guard import extend, load_endpoints
    from pos_guard_replay import TAGS, audit
    from pos_pareto import dynamic, load
    from pos_query_summary import receipts, summarize
    from verify_frames import check


SETTINGS = {f"{cap}-{policy}": ("all", cap, policy)
            for cap in (500, 1000) for policy in ("measure", "best", "price", "local", "raw")}
SETTINGS.update(guardV5=("off", 1000, "best"), rawV5=("off", 1000, "raw"),
                zero=("all", 0, "best"), slack=("all", 2000, "best"))
QUERY_ARMS = {"500-measure", "500-best", "500-raw", "1000-measure", "1000-best", "rawV5"}
PHASES = ("first", "final")


def controls(root):
    info = json.loads((root / "guard-controls.json").read_text())
    with gzip.open(root / "endpoint-actions.csv.gz", "rb") as stream:
        rows = stream.readlines()
    check(set(info["physical"]) == {"lubm", "bsbm", "wd"}, "missing endpoint source")
    for suite, expected in info["physical"].items():
        prefix = suite.encode() + b","
        physical = b"".join(r.partition(b",")[2] for r in rows if r.startswith((prefix, b"suite,")))
        check(hashlib.sha256(physical).hexdigest() == expected["sha256"]
              and physical.count(b"\n") == expected["rows"] + 1, "different packed endpoint CRCs")
    memory = info["memory"]
    groups = ("directory", "base", "best", "best", "base", "directory")
    check([(r["calls_per_k"], r["mode"]) for r in memory] ==
          [(limit, label) for limit in (500, 1000) for label in groups], "invalid stress order")
    for r in memory:
        check(r["frames"] == 4896750 and r["cap"] == r["frames"] * r["calls_per_k"] // 1000
              and r["ns"] >= 0 and r["peak_rss_bytes"] >= 36 * r["frames"], "invalid stress result")
    return memory


def decisions(root):
    cases = defaultdict(dict)
    with gzip.open(root / "guard-summary.csv.gz", "rt") as stream:
        expected = csv.reader(stream)
        check(next(expected) == ["panel", "rate", "cap", "policy", "stored", "requested", "calls", "score"],
              "invalid guard header")
        for values, row in zip(audit(root, root / "guard-decisions.csv.gz"), expected, strict=True):
            check(list(map(str, values)) == row, "different replayed decision")
            panel, rate, cap, method, *totals = values
            cases[panel, rate, cap][method] = totals
    check(len(cases) == 324, "incomplete sweep")
    return cases


def metrics(plan):
    return [plan["stored"], plan["stored"] + plan["source"], plan["calls"], plan["cost"]]


def validate(build, reference, optimum):
    codec, limit, policy = SETTINGS[build["variant"]]
    check(build["status"] == build["oracle"]["status"] == "ok", "failed build")
    check((build["adaptive"], build["calls_per_k"], build["policy"]) == (codec, limit, policy),
          "wrong writer configuration")
    measured = policy == "measure"
    check(build["share"] == ("cap" if measured else "guard"), "wrong writer")
    base, plan = reference["plan"], build["plan"]
    magic = "RDFPOS10" if measured else "RDFPOS11" if codec == "off" else "RDFPOS12"
    check(plan["magic"] == magic and plan["rate"] == build["reads_per_k"] == 1000
          and plan["calls_per_k"] == limit, "wrong projection or price")
    n = plan["blocks"]
    check(n == 257 and plan["rows"] == build["rows"] == 65537
          and sum(plan.get(k, 0) for k in TAGS) == n, "missing frame")
    check(plan["cap"] == n * limit // 1000 and 0 <= plan["calls"] <= plan["cap"], "cap exceeded")
    check(plan["cost"] == 1000 * (2 * plan["stored"] + plan["source"]), "wrong cost")
    check(plan["stored"] + 36 * n + 56 == build["files"]["pos"]["bytes"], "wrong POS size")
    check(build["source_sha256"] == reference["source_sha256"] and
          build["oracle"]["dictionary_sha256"] == reference["oracle"]["dictionary_sha256"], "source drift")
    for name in ("spo", "osp", "pso", "dictionary.unified"):
        check(build["files"][name] == reference["files"][name], "changed sibling file")
    check(sum(f["bytes"] for f in build["files"].values()) == build["store_bytes"], "wrong store size")
    for current, previous in zip(build["oracle"]["comparisons"], reference["oracle"]["comparisons"], strict=True):
        keys = ("order", "rows", "checked_rows", "checked_blocks", "checked_sha256", "full")
        check(all(current[k] == previous[k] for k in keys), "different rows or incomplete verification")
        if current["order"] == "pos":
            check((current["formats"][1], current["identities"][1]) == (magic, plan["identity"]),
                  "POS directory mismatch")
    if measured:
        check(build["files"] == reference["files"] and metrics(plan) == metrics(base),
              "measured planner changed outputs")
    check(plan["optimum"] == (base["cost"] if measured else optimum) <= plan["cost"], "bad DP optimum")
    delta = [after - before for after, before in zip(metrics(plan), metrics(base))]
    check(delta[:3] == build["delta"], "missing resource regression")
    if policy == "raw":
        check(plan["cost"] == optimum, "nonoptimal raw plan")
    else:
        check(max(delta) <= 0, "guard failed")
    expected = [n, plan["stored"], plan["calls"], plan["source"]]
    check(len(plan["scans"]) == 6, "missing scan")
    for i, row in enumerate(plan["scans"]):
        check((row["gap"], int(row["pass"])) == ((0, 128, 65535)[i // 2], i % 2), "probe order drift")
        check([int(row[k]) for k in SCANS] == ([0] * 4 if i % 2 else expected), "probe traffic drift")
        check(int(row["rows"]) == 65537 and row["sha256"] == base["scans"][0]["sha256"], "scan drift")


def builds(root):
    prior = verified_builds(root)
    original = load(root / "cap-options.csv.gz")
    additions = load_endpoints(root / "guard-options.csv.gz", original)
    optima = {key: dynamic(extend(menu, key, additions, "both"), 1000) for key, menu in original.items()}
    checked = {}
    identities = {}
    for b in receipts(root / "guard-builds.jsonl.gz"):
        phase, suite, arm = b["phase"], b["suite"], b["variant"]
        key = phase, suite, arm
        check(key not in checked, "duplicate store")
        ids = b["boot_sha256"], b["binary_sha256"], b["probe_sha256"]
        check(identities.setdefault(phase, ids) == ids, "changed boot or binaries within phase")
        codec, limit, _ = SETTINGS[arm]
        previous = prior[suite, "capV5" if codec == "off" else f"cap{limit}"]
        optimum = optima[suite, "v5" if codec == "off" else "all"][257 * limit // 1000]
        validate(b, previous, optimum)
        checked[key] = b
    check(set(checked) == {(p, s, a) for p in PHASES for s in SUITES for a in SETTINGS}, "missing build")
    for suite in SUITES:
        for arm in SETTINGS:
            first, final = (checked[p, suite, arm] for p in PHASES)
            check(first["files"] == final["files"] and first["oracle"] == final["oracle"], "replay drift")
        for cap in (500, 1000):
            def price(method):
                plan = checked["final", suite, f"{cap}-{method}"]["plan"]
                return plan["cost"], plan["calls"]
            check(price("best") == min(price("price"), price("local")), "missed protected fallback")
    return checked


def stale(root):
    bad = list(receipts(root / "guard-stale.jsonl.gz"))
    expected = {("bsbm", arm) for arm in SETTINGS}
    expected.update(("lubm", arm) for arm in SETTINGS if arm[0].isdigit())
    check(len(bad) == len(expected) and {(r["suite"], r["arm"]) for r in bad} == expected,
          "missing stale-target attempt")
    for row in bad:
        check(row["status"] == "failed" and row["error"], "lost stale build failure")
        observed = "RDFIDX06" if row["adaptive"] == "all" else "RDFIDX05"
        check(row["observed_magic"] == observed and row["expected_magic"].startswith("RDFPOS"),
              "wrong stale arm")
    return len(bad)


def statistics(cases):
    methods = defaultdict(list)
    for plans in cases:
        for name, current in plans.items():
            if name == "base":
                continue
            delta = [a - b for a, b in zip(current, plans["base"], strict=True)]
            methods[name].append(delta)
    result = {}
    for name, rows in sorted(methods.items()):
        result[name] = dict(trials=len(rows), score_wins=sum(d[3] < 0 for d in rows),
                            resource_regressions=sum(max(d[:3]) > 0 for d in rows),
                            strict_wins=sum(max(d[:3]) < 0 for d in rows))
    return result


def build_summary(stores):
    cases = defaultdict(dict)
    for (phase, suite, _), b in stores.items():
        if phase == "final" and b["adaptive"] == "all" and b["calls_per_k"] in (500, 1000):
            policy = "base" if b["policy"] == "measure" else b["policy"]
            cases[suite, b["calls_per_k"]][policy] = metrics(b["plan"])
    controls = {}
    for phase in PHASES:
        for limit in (500, 1000):
            values = {}
            for field in ("cpu_s", "wall_s", "peak_rss_bytes", "peak_temporary_bytes"):
                changes = []
                for suite in SUITES:
                    old, new = (stores[phase, suite, f"{limit}-{mode}"][field] for mode in ("measure", "best"))
                    if old:
                        changes.append(100 * (new / old - 1))
                values[field] = dict(n=len(changes), median_percent=round(median(changes), 2),
                                     maximum_percent=round(max(changes), 2))
            controls[f"{phase}-{limit}"] = values
    return dict(resources=statistics(cases.values()), best_vs_measure=controls)


def query_table(root, stores):
    selected = [b for (phase, _, _), b in stores.items() if phase == "final"]
    query_rows = list(receipts(root / "guard-queries.jsonl.gz"))
    check({(r["label"], r["arm"]) for r in query_rows} ==
          {(s, a) for s in ("bsbm", "lubm") for a in QUERY_ARMS}, "missing guard query arm")
    for row in query_rows:
        if row["mode"] == "http":
            check(row["binary_sha256"] == stores["final", row["label"], row["arm"]]["binary_sha256"],
                  "wrong server binary")
    table = list(summarize(selected, query_rows, 12))
    pairs = defaultdict(dict)
    for row in query_rows:
        cap, _, policy = row["arm"].partition("-")
        if policy in ("measure", "best"):
            key = row["label"], row["mode"], row["stage"], cap, row["query"], row["round"]
            pairs[key][policy] = row[row["mode"] + "_ns"]
    groups = defaultdict(list)
    for (*group, _, _), pair in pairs.items():
        groups["-".join(group)].append(100 * (pair["best"] / pair["measure"] - 1))
    changes = {}
    for label, samples in sorted(groups.items()):
        check(len(samples) == 120, "missing query pair")
        changes[label] = dict(median_percent=round(median(samples), 2),
                              slower=sum(d > 0 for d in samples),
                              maximum_percent=round(max(samples), 2))
    return table, changes, sum(r["actual_count"] for r in query_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--query-table", type=Path)
    args = parser.parse_args()
    stress = controls(args.root)
    sweep = statistics(decisions(args.root).values())
    stores = builds(args.root)
    queries, changes, bindings = query_table(args.root, stores)
    if args.query_table:
        with args.query_table.open("w") as dest:
            out = csv.writer(dest, lineterminator="\n")
            out.writerow(["label", "mode", "arm", "stage", "n", "p50_ns", "p95_ns", "p99_ns",
                          "total_ns", "serial_service_per_s"])
            out.writerows(queries)
    print(json.dumps(dict(stale_preflight=stale(args.root), store_count=len(stores),
                          stress_runs=len(stress), queries=sum(q[4] for q in queries),
                          bindings=bindings, sweep=sweep, pilot=build_summary(stores),
                          best_vs_measure_query_changes=changes), indent=2))


if __name__ == "__main__":
    main()
