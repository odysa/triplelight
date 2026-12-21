#!/usr/bin/env python3
"""Verify the blinded prefix and all-pairs gap campaigns independently of the native reader."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from check_comparison import digest, require
from check_donor import traffic, work
from check_pairs import saved_other, validate_pairs
from donor_oracle import compare
from donor_pairs import LIMITS, schedule
from donor_prefixes import CACHE, config, sessions
from patch_panels import GRAPHS, PAIRS, PAIR_VERSION, PREFIXES, PREFIX_VERSION
import rank_checks


def trace(arm, lines, physical):
    shared = arm.startswith("AS")
    label = "combined-" if shared else "adaptive-"
    label += "reuse" if "-reuse" in arm else "words"
    if not arm.endswith("-cursor"):
        label += "-run-edge" if shared else "-edge"
        if arm.endswith(("-rank", "-patch")):
            label += "-" + arm.rsplit("-", 1)[-1]
    data = work(lines, label, physical)
    if arm.endswith("-cursor"):
        require(not any(line.startswith("packed_") for line in lines), "packed cursor")
    return data


def admission(arm, stats, triples):
    if stats["certificate.allocations"]:
        rank_checks.budget(stats, triples)
        require(arm.endswith(("-rank", "-patch")), "unexpected rank table")
    else:
        require(not (stats["certificate.published"] or stats["certificate.reused"] or
                     stats["patch.published"] or stats["patch.reused"]), "rank table missing")
    require(stats["patch.allocations"] == (stats["certificate.allocations"] if arm.endswith("-patch") else 0)
            and stats["patch.published"] <= 256 and
            stats["patch.bytes"] + stats["certificate.bytes"] <= 1 << 20,
            "excess table allocation")


def contrast(samples, before, after, tag, comparisons):
    """Compare all slots and preserve every signed per-request physical change."""
    base = samples[before]
    target = samples[after]
    require(len(base) == len(target), "unequal comparison")
    deltas = defaultdict(list)
    failures, changes = [], []
    for i, ((a, left), (b, right)) in enumerate(zip(base, target, strict=True)):
        for unit in ("calls", "bytes"):
            deltas[unit].append(right["all."+unit] - left["all."+unit])
        if before.endswith("-cursor"):
            continue
        report = rank_checks.compare(a, b)
        if report["changed"]:
            changes.append([i, report["changed"]])
        n = report["hits"]
        correction = Counter({"boundary.frames": n, "boundary.payload_bytes": 22*n})
        if saved_other(left, right, correction):
            failures.append(i)
    key = f"{tag}/{after}/{before}"
    result = dict(changed=changes, outside=failures)
    for field, values in deltas.items():
        result[field] = dict(more=sum(v > 0 for v in values), ties=values.count(0),
                             fewer=sum(v < 0 for v in values), delta=sum(values), per_query=values)
    comparisons[key] = result


def verify_prefix(row, case, mode, arm, cycle):
    require(row["status"] == "ok" and row["rows"] == case["rows"]
            and row["body_sha256"] == (sha256(b"").hexdigest() if mode == "count" else case["sha256"])
            and row["bytes"] == (0 if mode == "count" else 8*row["rows"]), "wrong ordered answer")
    require(row["wall_ns"] >= row["execution_ns"] > 0, "invalid clocks")
    physical = Counter()
    for field in ("bytes", "calls"):
        for label in ("pos", "all"):
            physical[label+"."+field] = row[label+"_"+field]
        require(row["all_"+field] == row["pos_"+field]+row["osp_"+field]
                and min(row["pos_"+field], row["osp_"+field]) >= 0, "unexpected prefix traffic")
    if mode == "cursor":
        require(not row["events"], "packed cursor activity")
        stats = Counter()
    else:
        stats = trace(arm, row["events"], False)
        predicted = Counter()
        if arm.endswith("-rank"):
            predicted.update(case["dense"])
        elif arm.endswith("-patch"):
            predicted.update(case["patches"])
        for kind, field in (("certificate", "dense"), ("patch", "patch")):
            require(stats[kind + ".published"] == (0 if cycle else predicted[field + ".published"])
                    and stats[kind + ".reused"] == (predicted[field + ".reused"] if cycle else 0),
                    "publication or reuse differs from independent slot model")
        hits = stats["certificate.reused"] + stats["patch.reused"]
        require(row["polls"] and stats["unary.calls"] == 1 and
                stats["unary.rows"] == case["rows"] == stats["access.matched_rows"]
                + stats["boundary.matched_rows"] + hits*256, "lost subject coverage")
    stats.update({"osp.bytes": row["osp_bytes"], "osp.calls": row["osp_calls"]})
    return stats, physical


def prefixes(rows, setup):
    controls = {f"{m}/{a}": config(m, a, PREFIXES) for m, a in sessions(PREFIXES)}
    require(setup["version"] == PREFIX_VERSION and setup["controls"] == controls
            and setup["cache_mb"] == CACHE and digest(setup["binary_sha256"]), "prefix protocol")
    cases = setup["cases"]
    require(len(cases) == (3808 if setup["graph"] == "sp2" else 23) and
            sum(c["pair"] for c in cases) == 23, "wrong case selection")
    geometry = Counter(setup["geometry"])
    require(geometry["tight"]+geometry["patch"] <= geometry["complete"] <= geometry["references"]
            and geometry["singles"] <= geometry["references"], "invalid geometry")
    counters, comparisons = defaultdict(Counter), {}
    count = 0
    for mode in ("cursor", "count", "stream"):
        selected = [a for m, a in sessions(PREFIXES) if m == mode]
        samples = [defaultdict(list), defaultdict(list)]
        for arm in selected:
            for cycle in (0, 1):
                for key, case in enumerate(cases):
                    record = next(rows)
                    tag = (mode, arm, cycle, key)
                    require(record["kind"] == "probe" and
                            tuple(record[k] for k in ("mode", "arm", "cycle", "key")) == tag,
                            "wrong native sequence")
                    try:
                        stats, physical = verify_prefix(record, case, mode, arm, cycle)
                    except ValueError as error:
                        raise ValueError(f"{tag} {error}") from error
                    counters[f"{mode}/{arm}/{cycle}"].update(stats+physical)
                    count += 1
                    if mode != "cursor" and arm != "A":
                        samples[cycle][arm].append((stats, physical))
            admission(arm, counters[f"{mode}/{arm}/0"] + counters[f"{mode}/{arm}/1"], setup["triples"])
        if mode != "cursor":
            for cycle, sample in enumerate(samples):
                for left, right in (("AS", "AS-rank"), ("AS-rank", "AS-patch")):
                    contrast(sample, left, right, f"{mode}/{cycle}", comparisons)
    return dict(probes=count, keys=len(cases), geometry=setup["geometry"], totals=counters,
                comparisons=comparisons)


def pairs(rows, setup):
    require(setup["version"] == PAIR_VERSION and setup["limits"] == LIMITS
            and setup["rayon_threads"] == 1 and setup["arms"] == {k: list(v) for k, v in PAIRS.items()},
            "pair protocol")
    cases = validate_pairs(setup)
    require(len(cases) == 276, "wrong pair population")
    samples, counters, comparisons = defaultdict(list), defaultdict(Counter), {}
    calls = Counter()
    for kind, mode, arm, turn in schedule(PAIRS):
        startup = None
        for cycle in ((0, 1) if kind == "worker" else (0,)):
            for key, case in enumerate(cases):
                row = next(rows)
                tag = (kind, mode, arm, turn, cycle, key)
                require(tuple(row[k] for k in ("kind", "mode", "arm", "turn", "cycle", "key")) == tag
                        and row["status"] == "ok" and row["typed"] == case["expected"],
                        f"missing or incorrect pair {tag}")
                if kind == "worker":
                    startup = startup or row["startup_ns"]
                    require(row["start"] == 1 and 0 < row[mode + "_ns"] <= row["wall_ns"]
                            and startup == row["startup_ns"] > 0 and row["bytes"] > 0
                            and row.get("id_rows", 1) == 1, "incomplete worker response")
                    calls[mode] += 1
                else:
                    stats = trace(arm, row["events"], True)
                    physical = traffic(row["cache"], stats)
                    samples[arm].append((stats, physical))
                    counters[arm].update(stats+physical)
                    calls["diagnostics"] += 1
        if kind == "diagnostic":
            admission(arm, counters[arm], setup["triples"])
    for mode in ("stream", "reuse"):
        base = "AS-" + mode
        for left, right in ((base, base+"-rank"), (base+"-rank", base+"-patch"),
                            ("AS-cursor", base+"-patch"), ("A-cursor", base+"-patch")):
            contrast(samples, left, right, "pairs", comparisons)
    return dict(calls=calls, pairs=len(cases), empty=sum(c["matches"] == 0 for c in cases),
                totals=counters, comparisons=comparisons)


def verify(source, mode, graph, cell):
    rows = iter(source)
    setup = next(rows)
    require(setup["kind"] == "setup" and setup["graph"] == graph and setup["cell"] == cell,
            "wrong trial")
    compare(setup["files"]["A"], setup["files"]["AS"])
    report = (pairs if mode == "pairs" else prefixes)(rows, setup)
    require(next(rows) == {"kind":"complete", "failures":0} and next(rows, None) is None,
            "incomplete campaign")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prefixes", "pairs"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    for label, layout in GRAPHS:
        name = f"{label}-{layout}"
        with gzip.open(args.source / (name + ".jsonl.gz"), "rt") as raw:
            result = verify(map(json.loads, raw), args.mode, label, layout)
        print(name, result.get("probes", result.get("calls")), flush=True)
        (args.output / (name + ".json")).write_text(json.dumps(result, indent=2, sort_keys=True)+"\n")
