"""Verify the redacted Linux reader crossover receipts offline. No engine or private dataset required."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import identity
    import metrics
    import records
    from records import require, PHASES
finally:
    sys.path.pop(0)
for module in (identity, metrics, records):
    require(Path(module.__file__).resolve().parent == HERE, "module path mismatch")


def encode(result):
    return (json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def assignment(study, table, j, origin=0, pids=None):
    """Reconstruct the complete service ledger from independently checked observation rows."""
    job = table["services"][j]
    n, suite, mode = job["slots"] // 8, job["suite"], job["arm"]
    tag = f'{suite}-{job["block"]:02}'
    logs, diagnostics, workers, phases = {}, {}, [], {}
    active = "stock" if mode == "stock" else "offsets"
    scans = table["cache"][12*j : 12*j+12]
    for w in table["workers"][4*j : 4*j+4]:
        api, phase, i = w["api"], w["condition"], w["worker"]
        key = phase + "/" + api
        diagnostics[key] = dict(completed=w["completed"], errors=[], exit=w["exit"],
                                pid=i if pids is None else pids[i], signals=[] if api == "embedded" else ["SIGTERM"],
                                stage="finished", timed_out_slots=[], timeout=False)
        for name in ("launch", "stdout", "stderr"):
            suffix = "launch.json" if name == "launch" else name
            logs[key + "/" + suffix] = w[name + "_sha256"]
        if api == "http":
            logs[key + "/receipts.jsonl"] = w["http_sha256"]
        resident = {r["step"]: records.residency(study, r)[active] for r in scans if r["worker"] == i}
        workers.append(dict(api=api, phase=phase, page_size=study["page_B"], peak_rss_B=w["peak_rss_bytes"],
                            process_wall_ns=w["elapsed_ns"], readiness_observed_ns=w["ready_after_ns"],
                            resident_at_start_pages=resident["before"], resident_at_exit_pages=resident["post"]))
    for offset, phase in enumerate(PHASES):
        trial = table["phases"][2*j + offset]
        order = [w["api"] for w in workers if w["phase"] == phase]
        sections = {}
        for w in table["workers"][4*j + offset : 4*j + 4 : 2]:
            for frame in table["passes"][w["worker"]*2 : w["worker"]*2+2]:
                sections[w["api"] + "/" + frame["sweep"]] = dict(
                    planned=frame["calls"], rows=frame["rows"], verified=frame["verified"])
        passed = sum(section["verified"] for section in sections.values())
        phases[phase] = dict(api_order=order, block=job["block"], errors=[],
                            manifest_sha256=study["images"][active]["MANIFEST"]["sha256"],
                            mode=mode, ok=True, planned=4*n, sections=sections, statuses={"ok": passed},
                            suite=suite, verified=passed, version="slimquery-reader-341-v1",
                            **{k: v for k, v in trial.items() if k.endswith("_sha256")})
    transport = dict(end_ns=origin + job["end_ns"], mode=mode, panel=tag, result_sha256=job["result_sha256"],
                     workers=workers)
    return dict(id=f'{tag}-{job["position"]}', slots=job["slots"], ok=True, started=True,
                diagnostics=dict(error=None, rc=job["rc"], stop=None, workers=diagnostics),
                verification=dict(errors=[], logs=logs, ok=True, phases=phases, transport=transport))


def census(jobs):
    cohorts = {}
    for suite in records.SIZES:
        group = [row for row in jobs if row["verification"]["transport"]["panel"].startswith(suite + "-")]
        observed = [w for row in group for w in row["diagnostics"]["workers"].values()]
        statuses = Counter()
        for row in group:
            for phase in row["verification"]["phases"].values():
                statuses.update(phase["statuses"])
        n = sum(row["slots"] for row in group)
        cohorts[suite] = dict(planned=n, planned_workers=4 * len(group), observed_workers=len(observed),
                              started=len(group), not_started=0, statuses=dict(statuses),
                              verified=sum(w["completed"] for w in observed), verified_arms=len(group),
                              worker_timeouts=sum(w["timeout"] for w in observed),
                              nonzero_services=sum(row["diagnostics"]["rc"] != 0 for row in group))
        require(statuses == {"ok": n} and cohorts[suite]["verified"] == n, "completion census")
    return cohorts


def printed_means(data, changes):
    """Retain the measured Linux encoding only for documented adjacent-float libm differences."""
    seen = set()
    for entry in changes:
        cell, contrast, split, key = entry["path"]
        require(split in {"order_splits", "by_leading_api"} and (cell, contrast, split, key) not in seen,
                "rounding field")
        seen.add((cell, contrast, split, key))
        result = data["observations"][cell]["contrasts"][contrast][split]
        raw = result[key]
        reported = entry["linux"]
        require(raw == entry["portable"] and raw != reported and math.isfinite(reported) and
                math.nextafter(raw, reported) == reported, "rounding distance")
        result[key] = reported


def reconstruct(study, table, rounding, *, names=None, pids=None, origin=0):
    """Call after records.check. The optional identity mapping is for the private exporter's in-memory check."""
    jobs = [assignment(study, table, j, origin, pids) for j in range(len(table["services"]))]
    require(study["contrasts"] == metrics.PAIRS and study["selection"] == metrics.RULE, "contrast registration")
    detail, tsv = metrics.report(table, names)
    require(tsv.count(b"\n") == 242689, "paired coverage")
    printed_means(detail, rounding)
    summary = dict(assignments=jobs, cohorts=census(jobs), errors=[], ok=True, scheduled=study["slots"],
                   plan=study["sha256"]["registration"], metrics=detail)
    return summary, tsv


def replay(prior=None, *, panel_data=None, original=None):
    """Return a checked redacted summary dict and the complete redacted matched TSV as bytes."""
    records.check_files()
    study, table = records.read()
    records.check(study, table)
    if prior is not None:
        records.check_prior(Path(prior), study, table)
    output = json.loads((HERE / "receipts/replay.json").read_bytes())
    if panel_data is not None:
        require(prior is not None, "--panel-data needs --prior")
        identity.panel(study, table, Path(panel_data), Path(prior))
    if original is not None:
        private = identity.private_mapping(study, table, Path(original))
        historical, tsv = reconstruct(study, table, output["rounding"], **private)
        require(sha256(tsv).hexdigest() == records.PRIVATE["pairs"], "original paired digest")
        require(sha256(encode(historical)).hexdigest() == records.PRIVATE["summary"], "original summary digest")
        del historical, tsv, private
    require(len(output["rounding"]) == 3, "rounding disclosure")
    summary, pairs = reconstruct(study, table, output["rounding"])
    require(sha256(pairs).hexdigest() == output["pairs_sha256"] == summary["metrics"]["pairs_sha256"],
            "paired digest")
    raw = encode(summary)
    require(sha256(raw).hexdigest() == output["summary_sha256"], "summary digest")
    return json.loads(raw), pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, help="also authenticate the earlier slim-wd-queries-01 directory")
    parser.add_argument("--panel-data", type=Path, help="also check private --emit data from the prior panel")
    parser.add_argument("--original", type=Path, help="verify both original digests from the restricted archive")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--summary", action="store_true", help="write the redacted controller JSON to stdout")
    kind.add_argument("--pairs", action="store_true", help="write the redacted matched TSV to stdout")
    args = parser.parse_args()
    summary, pairs = replay(args.prior, panel_data=args.panel_data, original=args.original)
    if args.summary:
        sys.stdout.buffer.write(encode(summary))
    elif args.pairs:
        sys.stdout.buffer.write(pairs)
    else:
        print("Verified 128 services, 512 workers, 161,792 calls and 242,688 matched rows.")
        if args.panel_data:
            print("Verified 16 manifests, 256 typed streams and original paired digest.")
        if args.original:
            print("Verified both original Linux digests using identity fields in memory.")
        print(sha256(encode(summary)).hexdigest(), " summary.json")
        print(sha256(pairs).hexdigest(), " pairs.tsv")


if __name__ == "__main__":
    main()
