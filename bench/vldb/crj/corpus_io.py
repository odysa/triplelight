#!/usr/bin/env python3
"""Separate recorded cgroup I/O and pressure from clock changes in the full CRJ sweeps."""
import argparse
from collections import Counter
import gzip
from pathlib import Path
from statistics import geometric_mean, median
import sys

import corpus
import corpus_order as order
import corpus_pack as cp
from corpus_pack import POLICIES, digest, encoded, parse, require, same, uint, wd

COUNTERS = tuple(k for k in wd.METRICS if k != "peak_bytes")


def binding(run):
    evidence = run["evidence"]["inputs_sha256"]
    return dict(format="crj-io-v1", tag=run["tag"], coverage_sha256=digest(encoded(run)),
                samples_sha256=evidence["samples.jsonl"], workers_sha256=evidence["cgroups.jsonl"])


def pack(root, run):
    tag = run["tag"]
    require(same(run, cp.pack(root, tag)), "different source archive")
    sweep = order.Sweep(run)

    def rows(name):
        raw = (root / tag / name).read_bytes()
        require(run["evidence"]["inputs_sha256"][name] == digest(raw), "counter input drift")
        return list(map(parse, raw.splitlines()))

    attempts = rows("samples.jsonl")
    workers = rows("cgroups.jsonl")
    require([a["case"] for a in attempts] == sweep.keys
            and same(wd.segments(workers, attempts, run["evidence"]["budgets"]["cgroup_v2"]), sweep.segments),
            "worker or slot alignment")
    result = dict(**binding(run), ready={k: [w["ready"][k] for w in workers] for k in COUNTERS},
                  requests={k: [r["cgroup"][k + "_delta"] for r in attempts] for k in COUNTERS})
    validate(result, run)
    return result


def validate(data, run):
    info = binding(run)
    require(data.keys() == info.keys() | {"ready", "requests"} and same({k: data[k] for k in info}, info),
            "counter receipt binding")
    sweep = order.Sweep(run)
    for name, n in (("ready", len(sweep.segments)), ("requests", len(sweep.keys))):
        block = data[name]
        require(block.keys() == set(COUNTERS) and all(isinstance(v, list) and len(v) == n and all(map(uint, v))
                                                       for v in block.values()), "missing or invalid counters")
    summary = {}
    for metric in COUNTERS:
        initial, values = data["ready"][metric], data["requests"][metric]
        final = [worker[metric] for worker in sweep.segments]
        require(all(map(uint, final)), "unavailable final meter")
        worker, subtotal = 0, 0
        for key, count in zip(sweep.keys, values, strict=True):
            subtotal += count
            if metric == "oom_kill":
                require(not count or sweep.states[key] == "worker_oom", "unattributed kill")
            if key == sweep.segments[worker]["last"]:
                require(initial[worker] + subtotal <= final[worker], "counter exceeds worker envelope")
                worker += 1
                subtotal = 0
        require(worker == len(final), "unfinished cgroup segment")
        summary[metric] = dict(final=sum(final), ready=sum(initial), requests=sum(values),
                               unassigned=sum(final) - sum(initial) - sum(values), positive_slots=sum(bool(n) for n in values))
    return summary


def compare(control, candidate, cases):
    """Keep signed ratios and losses within the complete typed intersection only."""
    selected = [k for k in cases if control.states[k] == "ok" and control.outcomes[k] == candidate.outcomes[k]]
    x, y = ([s.clocks[k][1] for k in selected] for s in (control, candidate))
    ratios = [a / b for a, b in zip(x, y)]
    changes = [b - a for a, b in zip(x, y)]
    return dict(attempts=len(cases), matched=len(selected), control_ns=sum(x), candidate_ns=sum(y),
                sum_ratio=round(sum(x) / sum(y), 8) if ratios else None,
                median_ratio=round(median(ratios), 8) if ratios else None,
                geometric_mean_ratio=round(geometric_mean(ratios), 8) if ratios else None,
                faster=sum(n < 0 for n in changes), slower=sum(n > 0 for n in changes),
                tied=changes.count(0), wall_delta_ns=sum(candidate.clocks[k][0] - control.clocks[k][0] for k in cases),
                transitions=Counter(control.states[k] + "->" + candidate.states[k] for k in cases))


def joined(left, right, active):
    control, a = left
    candidate, b = right
    require(control.mode == candidate.mode and control.keys == candidate.keys, "I/O pairing")
    index = {k: i for i, k in enumerate(control.keys)}

    def partition(metric, keys):
        slots = {t: [] for t in ("00", "01", "10", "11")}
        for key in keys:
            code = "".join("1" if data["requests"][metric][index[key]] else "0" for data in (a, b))
            slots[code].append(key)
        return {k: compare(control, candidate, cases) for k, cases in slots.items()}

    results = {}
    for name, keys in (("all", control.keys), ("active", active), ("outside", [k for k in control.keys if k not in active])):
        out = compare(control, candidate, keys)
        for metric in ("read_bytes", "max_events"):
            strata = partition(metric, keys)
            require(all(sum(row[k] for row in strata.values()) == out[k]
                        for k in ("attempts", "matched", "control_ns", "candidate_ns", "faster", "slower", "tied",
                                  "wall_delta_ns")), "counter split disagreement")
            out[metric] = strata
        results[name] = out
    return results


def load(folder, runs, tag):
    raw = gzip.decompress((folder / "io" / f"{tag}.json.gz").read_bytes())
    data = parse(raw)
    require(raw == encoded(data), "noncanonical counter receipt")
    return (order.Sweep(runs[tag]), data), dict(sha256=digest(raw), counters=validate(data, runs[tag]))


def ledger(left, right, active):
    control, candidate = left[0], right[0]
    headings = [f"{arm}_{k}" for arm in ("control", "candidate")
                for k in ("status", "wall_ns", "typed_ns", *COUNTERS)]
    lines = ["\t".join(["case", "active", *headings])]
    for i, key in enumerate(control.keys):
        row = [key, int(key in active)]
        for sweep, data in (left, right):
            require(sweep.keys[i] == key, "counter order drift")
            row.extend([sweep.states[key], *sweep.clocks[key], *(data["requests"][k][i] for k in COUNTERS)])
        lines.append("\t".join(str(v) if v is not None else "" for v in row))
    return ("\n".join(lines) + "\n").encode()


def report(folder, runs, hashes, policy):
    verified = order.report(runs, hashes, policy)
    active = [k for k, rows in runs[corpus.OBSERVER]["observations"].items() if any(b["eligible"] for b in rows)]
    summaries, comparisons, tables = {}, {}, {}
    for mode, pair in verified["comparisons"].items():
        tags = [pair["control"], pair["candidate"]]
        (a, summaries[tags[0]]), (b, summaries[tags[1]]) = [load(folder, runs, t) for t in tags]
        comparisons[mode] = joined(a, b, active)
        tables[mode] = ledger(a, b, active)
    require(comparisons, "no available comparisons")
    return dict(format="crj-io-comparison-v1", policy=policy, observer_sha256=hashes[corpus.OBSERVER],
                summaries=summaries, comparisons=comparisons, pending=verified["pending"],
                ledger_tsv_sha256={m: digest(raw) for m, raw in tables.items()}), tables


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--policy", choices=POLICIES, required=True)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--pack", type=Path)
    action.add_argument("--rows", choices=order.MODES)
    action.add_argument("--verify", type=Path)
    p.add_argument("--complete", action="store_true")
    args = p.parse_args()
    runs, hashes = corpus.load(args.folder)
    if args.pack:
        (args.folder / "io").mkdir(exist_ok=True)
        groups = order.report(runs, hashes, args.policy)["comparisons"]
        require(groups, "missing candidate")
        for pair in groups.values():
            for role in ("control", "candidate"):
                tag = pair[role]
                cp.publish(args.folder / "io", tag, pack(args.pack, runs[tag]))
    result, tables = report(args.folder, runs, hashes, args.policy)
    if args.rows:
        require(args.rows in tables, "missing interface")
        sys.stdout.buffer.write(tables[args.rows])
    elif args.verify:
        require(args.verify.read_bytes() == encoded(result), "I/O report drift")
    elif not args.pack:
        sys.stdout.buffer.write(encoded(result))
    if args.complete and result["pending"]:
        raise SystemExit("incomplete I/O comparison")


if __name__ == "__main__":
    main()
