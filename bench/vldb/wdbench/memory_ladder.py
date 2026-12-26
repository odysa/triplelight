#!/usr/bin/env python3
r"""Offline W2 WDBench gate audit, one interface and one Linux boot per report.

Use the external W2 (2baee2c5f) delegated.sh on a dedicated host, serially.
Predeclare cap order and scope. Alternate A/P order across 12, 8, 4, 2 GiB.
Keep each repeat in a fresh root. Use absolute paths and a dedicated disk TMPDIR.
Example Bash for ONE cell, with mode=ids or http, cap in GiB, arm=A or P,
worker the corresponding executable, policy=fixed and cache=6144.

    flags=()
    if [[ $arm == P ]]; then
        flags=(--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting)
    fi
    dir="$root/$policy-$cap-$arm-$mode"
    [[ ! -e $dir && ! -e $dir.log && ! -e $dir.exit ]] || exit 2
    rc=0
    RAYON_NUM_THREADS=4 bash "$w/delegated.sh" "$source" "$store" "$dir" \
        "--$mode" "$worker" --suite gate --isolated-bnodes --reference "$v3" \
        --cgroup-memory-mb "$((cap*1024))" --cache-mb "$cache" --memory-mb 1024 \
        --startup-timeout 300 --timeout 60 --grace 2 --max-rows 100000 \
        --max-bytes 33554432 "${flags[@]}" >"$dir.log" 2>&1 || rc=$?
    printf '%s\n' "$rc" >"$dir.exit"

Retain logs and raw folders even after failures. Continue all registered cells.
Use hashes from the independent build/store records for that interface.

    python3 -B "$w/memory_ladder.py" "$root" "$out" --mode ids --reference "$v3" \
        --manifest "$manifest_sha" --stock "$stock_sha" --paid "$paid_sha"

Omit --paid for A alone. Use --caps 4 for a preregistered single-cap pair.
Only after fixed-cache runs, use policy=repriced and a predeclared smaller
cache in a separate directory per arm. Add e.g. --reprice 4 2048 to audit
that secondary treatment alongside fixed runs. Never select a winner per cap.

The registered host has 16,328,796 KiB of RAM. Exclude 16/32 GiB from this
boot. The delegated 13 GiB ancestor includes a sibling driver. Worker peak
includes startup and charged file pages. Cache is a lazy target independent
of the spilling query budget. Target oversubscription at 4/2 GiB is intentional.
Fresh workers can inherit a warm OS cache. Receipts cannot certify host RAM,
serial execution, source-to-binary provenance, startup timeout, a cold cache,
or store content beyond the manifest and count. Keep the external schedule
and verification log. This is a 30-query gate only. Audit exit 1 after writing
reports a nonzero launcher status. Query failures can occur even with exit 0.
"""

import argparse
from datetime import datetime
from itertools import combinations
from pathlib import Path

import paired_metrics as metrics
from audit_pack import FAILURES, LIMITS, encoded, ordered, parse, require, same, sha, uint
from cgroup_v2 import COUNTERS
from paired_cases import SELECTION
from paired_runs import load
from prepare import digest
from run import ISOLATED_BNODES, compare

V3 = SELECTION["reference_sha256"]
CAPS = (12, 8, 4, 2)
STRATEGY = {"A": {}, "P": dict(crj="meeting", crj_anchor="frontier",
                              physical=dict(chain="paid-pivots", product="anchors", sip="auto"))}
REVISIONS = {"W2": "2baee2c5fad679cfe20cde8da73ad8b8dcd2e857",
             "A": "e7110ab72614d89283e0318f4a3519232be670b6",
             "P": "83eafe4243f60b9a3620b5d4ee3261bd68a6db89"}
STARTUP = {"startup_oom", "startup_timeout", "startup_failure"}
GAUGES = {"current_bytes", "peak_bytes", "anon_bytes", "file_bytes"}
KEYS = [c.key for c in ordered("gate")]


def snapshot(values, delta=False):
    fields = {k + "_delta" for k in COUNTERS} if delta else set(COUNTERS)
    optional = fields if delta else {"read_bytes", "pgmajfault"}
    require(values.keys() == GAUGES | fields and all(
        uint(v) or (k in optional and v is None) for k, v in values.items()), "invalid worker snapshot")


def lifetimes(run, rows):
    """Allow startup failures and kills discovered at reap without blaming the last completed query."""
    require(run.segments and [r["start"] for r in rows] == sorted(r["start"] for r in rows),
            "missing or reordered worker lifetimes")
    for index, leaf in enumerate(run.segments, 1):
        ready, final, stop = leaf["ready"], leaf["final"], leaf["reason"]
        group = [r for r in rows if r["start"] == index]
        last = index == len(run.segments)
        require(leaf.keys() == {"mode", "start", "reason", "ready", "final", "worker_exit", "controls"}
                and uint(leaf["start"], 1) and (leaf["worker_exit"] is None or type(leaf["worker_exit"]) is int),
                "invalid worker ledger")
        snapshot(final)
        require(bool(final["oom_kill"]) == (stop in {"startup_oom", "worker_oom"}), "inconsistent OOM exit")
        if ready is None:
            require(last and not group and len(rows) < len(run.samples) and stop in STARTUP | {"interrupted"},
                    "invalid startup failure")
            continue
        snapshot(ready)
        require(group or (last and stop in {"interrupted", "worker_oom"}), "missing worker attempts")
        peak = ready["peak_bytes"]
        for n, row in enumerate(group, 1):
            snap = row["cgroup"]
            snapshot(snap, True)
            require(not snap["oom_kill_delta"] or row["status"] == "worker_oom", "unattributed kill")
            require(peak <= snap["peak_bytes"], "decreasing peak")
            peak = snap["peak_bytes"]
            if row.get("aborted"):
                require(n == len(group) and stop == row["status"], "wrong abort boundary")
        require(peak <= final["peak_bytes"], "invalid final peak")
        for key in ("max_events", "oom", "oom_kill"):
            delta = sum(r["cgroup"][key + "_delta"] or 0 for r in group)
            require(ready[key] + delta <= final[key], "worker counters exceed lifetime")
        if not group or not group[-1].get("aborted"):
            allowed = {"complete", "interrupted"} if last else {"exited_between_requests"}
            require(stop in allowed | {"worker_oom"}, "missing abort or restart")


def check_run(run, mode, cap, cache, arm, binary, manifest, answers, rc):
    p = run.protocol
    require(run.mode == mode and run.inputs["worker_sha256"] == binary
            and same(run.inputs["strategy"], STRATEGY[arm]), "wrong arm, interface or binary")
    expected = dict(LIMITS, suite="gate", system="Linux", rayon_num_threads="4", memory_mib=1024,
                    manifest_sha256=manifest, blank_node_check=ISOLATED_BNODES, cross_variant=False,
                    reference_sha256=V3, cache_mib=cache)
    require(all(p[k] == v for k, v in expected.items()) and p["cgroup_v2"]
            and p["cgroup_v2"]["memory.max"] == cap << 30, "different gate controls")
    rows = [row for row in run.samples.values() if row]
    for row in rows:
        require(row["reference"] == compare(row, answers.get(row["case"])), "wrong V3 verdict")
        # No isolated-blank V3 addition is in the frozen 30-case gate.
        require(row["reference"] != "match" or "blank_nodes" not in row, "unexpected blank match")
    lifetimes(run, rows)
    if not rc:
        require(len(rows) == len(run.samples) and all(r["reference"] != "mismatch" for r in rows)
                and run.segments[-1]["reason"] != "interrupted", "inconsistent successful exit")
    return {k: v for k, v in p.items() if k not in {"cache_mib", "cgroup_v2"}}


def summarize(run):
    summary = metrics.summary(run, run.samples)
    # Keep refusals, OOM, query limits, timeouts and unsupported features distinct.
    del summary["funnel"]
    summary["gate_verified_per_request_s"] = None if summary["unattempted"] else summary["correct_per_wall_s"]
    cases = {}
    for key, row in run.samples.items():
        case = dict(outcome=metrics.outcome(row))
        if row:
            case.update(start=row["start"], wall_ns=row["wall_ns"], native_ns=row.get(run.mode + "_ns"),
                        typed=row.get("typed"), blank_nodes=row.get("blank_nodes"), cgroup=row["cgroup"])
            for field in ("bytes", "observed_rows", "id_rows", "http_status"):
                if field in row:
                    require(uint(row[field]), "invalid request counter")
                    case[field] = row[field]
            if row.get("aborted"):
                require(row["worker_exit"] is None or type(row["worker_exit"]) is int, "invalid worker exit")
                case.update(aborted=True, worker_exit=row["worker_exit"])
        cases[key] = case
    return dict(inputs=run.inputs, summary=summary, memory=metrics.memory(run), lifetimes=run.segments, cases=cases)


def contrast(left, right, runs, cells):
    pair = dict(left=left, right=right)
    if left not in runs or right not in runs:
        return dict(pair, available=False)
    a, b = runs[left], runs[right]
    x, y = (cells[k]["summary"]["gate_verified_per_request_s"] for k in (left, right))
    full = x is not None and y is not None
    delta = metrics.comparison(a, b, a.samples, timed=full)
    del delta["funnel_transitions"]
    if full:
        delta["right_minus_left_peak_bytes"] = (cells[right]["memory"]["max_worker_peak_bytes"]
                                                 - cells[left]["memory"]["max_worker_peak_bytes"])
        delta["right_minus_left_outcomes"] = {
            k: cells[right]["summary"]["outcomes"][k] - cells[left]["summary"]["outcomes"][k]
            for k in ("verified_match", "memory_limit", "worker_oom", "timeout", "client_timeout")
        }
    return dict(pair, available=True, right_over_left_verified_rate=y / x if x and y is not None else None, **delta)


def interrupted(folder, files, mode):
    """Keep observed failures even when the supervisor died before flushing its ledgers."""
    raw = {f: (folder / f).read_bytes() for f in files if (folder / f).is_file()}
    prefix = {}
    for key, line in zip(KEYS, raw.get("samples.jsonl", b"").splitlines(keepends=True)):
        if not line.endswith(b"\n"):
            break
        row = parse(line)
        require(row["case"] == key and row["mode"] == mode and row["status"] in FAILURES | {"ok"},
                "invalid interrupted prefix")
        prefix[key] = row["status"]
    return dict(selected=len(KEYS), attempted=None, outcomes_unknown=len(KEYS),
                unscored_prefix=prefix, retained_sha256={k: digest(v) for k, v in raw.items()})


def audit(args):
    raw = args.reference.read_bytes()
    require(digest(raw) == V3, "expected pinned isolated V3")
    reference = parse(raw)
    answers = reference["answers"]
    workers = {"A": args.stock}
    if args.paid is not None:
        workers["P"] = args.paid
    require(all(sha(v) for v in (args.manifest, *workers.values()))
            and len(set(workers.values())) == len(workers), "invalid or aliased binary/manifest hashes")
    caps, secondary = args.caps, dict(args.reprice)
    require(caps and len(caps) == len(set(caps)) and set(caps) <= set(CAPS), "invalid or duplicate caps")
    require(len(secondary) == len(args.reprice) and all(c in caps and 0 < n < 6144 for c, n in secondary.items()),
            "secondary cache must be explicit, smaller and paired with a fixed cell")
    protocol, runs, cells, names = None, {}, {}, {}
    for policy, schedule in (("fixed", dict.fromkeys(caps, 6144)), ("repriced", secondary)):
        for cap, cache in schedule.items():
            for arm, binary in workers.items():
                name = names[policy, cap, arm] = f"{policy}-{cap}-{arm}-{args.mode}"
                folder = args.root / name
                status = folder.with_suffix(".exit").read_bytes()
                rc = int(status)
                require(0 <= rc <= 255 and status.strip() == str(rc).encode(), "invalid external exit code")
                cell = cells[name] = dict(worker_gib=cap, cache_mib=cache, exit_code=rc, exit_sha256=digest(status))
                files = ("receipt.json", "coverage.json", "samples.jsonl", "cgroups.jsonl")
                missing = [f for f in files if not (folder / f).is_file()]
                truncated = [f for f in files if f not in missing and f.endswith(".jsonl")
                             and (folder / f).stat().st_size and not (folder / f).read_bytes().endswith(b"\n")]
                if missing or truncated:
                    require(rc != 0, "missing successful receipt")
                    cell.update(missing=missing, truncated=truncated, **interrupted(folder, files, args.mode))
                    continue
                run, = load(folder)
                current = check_run(run, args.mode, cap, cache, arm, binary, args.manifest, answers, rc)
                require(protocol is None or same(protocol, current), "changed boot, kernel or controls")
                header = (folder / "receipt.json").read_bytes()
                require(digest(header) == run.inputs["sha256"]["receipt.json"], "receipt changed during replay")
                cell["started_utc"] = parse(header)["timestamp"]
                datetime.strptime(cell["started_utc"], "%Y-%m-%dT%H:%M:%SZ")
                protocol = current
                runs[name] = run
                cell.update(summarize(run))

    def pair(a, b):
        return contrast(names[a], names[b], runs, cells)

    return dict(format="wdbench-memory-ladder-v1", interface=args.mode, protocol=protocol,
                declared_revisions=REVISIONS, workers_sha256=workers, manifest_sha256=args.manifest, reference_sha256=V3,
                reference_missing_ids=[k for k in KEYS if k not in answers],
                limits="Worker memory.max in GiB. Peak is lifetime charged memory, including startup and cache.",
                rates="Request wall seconds include failed requests but exclude startup, restarts and driver scoring. "
                      "Partial rates describe attempted prefixes only. Gate rates require all 30 attempts.",
                cells=cells, incomplete_receipts=sorted(cells.keys() - runs.keys()),
                fixed_cross_cap=[pair(("fixed", a, w), ("fixed", b, w))
                                 for w in workers for a, b in combinations(caps, 2)],
                fixed_controls=[pair(("fixed", c, "A"), ("fixed", c, "P")) for c in caps if "P" in workers],
                secondary_controls=[pair(("repriced", c, "A"), ("repriced", c, "P"))
                                    for c in secondary if "P" in workers],
                secondary_cache=[pair(("fixed", c, w), ("repriced", c, w)) for c in secondary for w in workers])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("ids", "http"), required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--manifest", required=True, help="immutable store MANIFEST SHA-256")
    parser.add_argument("--stock", required=True, help="A executable SHA-256")
    parser.add_argument("--paid", help="P executable SHA-256, omit for stock-only sweep")
    parser.add_argument("--caps", nargs="+", type=int, default=CAPS)
    parser.add_argument("--reprice", nargs=2, type=int, metavar=("GIB", "CACHE_MIB"), action="append", default=[])
    args = parser.parse_args(argv)
    report = audit(args)
    with args.output.open("xb") as out:
        out.write(encoded(report))
    return int(any(cell["exit_code"] for cell in report["cells"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
