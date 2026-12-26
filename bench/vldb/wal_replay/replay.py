"""Replay both schedules and emit separate absolute and normalized tail summaries."""
import argparse
import csv
from gzip import decompress
import json
from pathlib import Path
import sys
import zlib

if __package__:
    from . import bundle as b, readout
    from .frozen import gates, lifecycle_tail as tail
else:
    import bundle as b
    import readout
    from frozen import gates, lifecycle_tail as tail

receipt = b.receipt


def replay_one(name, meta):
    """Run the pinned verifier and require the original reduction, byte for byte."""
    path = b.EVIDENCE / f"{name}.json.gz"
    packed = b.checked(path, b.PUBLIC[name])
    payload = decompress(packed)
    b.same(b.digest(payload), meta["payload_sha256"], "public payload")
    report = receipt.parse(payload)
    b.bind(name, meta, report)
    minimum = meta["schedule"]["min_completed"]
    coverage = tail.review(path, minimum, b.PUBLIC[name])
    gate = gates.reduce(report, coverage, meta["execution"], minimum)
    index = meta["index"]
    for filename, result in (("coverage.json", coverage), ("reduction.json", gate)):
        b.same(b.digest(b.pretty(result)), index["files"][filename], f"historical {filename}")
    b.same(index["status"], int(not gate["eligible"]), "original verdict")
    return report, coverage, gate


def endpoints(ordinal, name, meta, report, gate):
    query_ms = report["settings"]["query_ms"]
    slots = [gates.slot(t["index"], t["label"], t, query_ms) for t in report["trials"]]
    return dict(ordinal=ordinal, preset=name, index_sha256=b.INDEX[name],
                receipt_sha256=meta["index"]["files"]["receipt.json.gz"],
                status=meta["index"]["status"], evidence="replayed", tail_eligible=gate["eligible"],
                reasons=gate["reasons"], outcomes=report["outcomes"], slots=slots)


def summarize(name, meta, report, coverage, gate):
    return dict(
        preset=name, protocol=report["protocol"], triples=report["triples"],
        status=meta["index"]["status"], qualified=gate["qualified"],
        tail_eligible=gate["eligible"], reasons=gate["reasons"], minimum=gate["minimum"],
        outcomes=readout.outcomes(report),
        late_completed_reads=sum(row["late"] for row in gate["processes"] if "late" in row),
        historical_normalized=gate["comparisons"],
        p99=readout.comparisons(coverage, gate),
        operating_points=readout.operating_points(report) if gate["eligible"] else None,
        build_and_space=[readout.build_and_space(t) for t in report["trials"]],
        public_receipt_sha256=b.PUBLIC[name],
        checked_original_hashes={key: meta["index"]["files"][key]
                                 for key in ("coverage.json", "reduction.json", "schedule.json")},
    )


def replay(names):
    meta = b.metadata()
    runs, slots, reductions = [], [], {}
    for i, name in enumerate(names):
        report, coverage, gate = replay_one(name, meta[name])
        reductions[name] = (coverage, gate)
        runs.append(summarize(name, meta[name], report, coverage, gate))
        slots.append(endpoints(i, name, meta[name], report, gate))
        del report
    missing = {stage: dict(peak_logical_bytes=None, peak_allocated_bytes=None,
                           bytes_during_overlapping_reads=None) for stage in gates.ACTIVE}
    old = receipt.encoded(dict(schema="q67-lifecycle-endpoints-v1", runs=slots,
                               unmeasured=missing)) + b"\n"
    if list(names) == list(b.INDEX):
        b.same(b.digest(old), b.ENDPOINTS, "combined historical endpoints")
    summary = dict(schema="q67-wal-readout-v1", revision=b.REVISION, runs=runs,
                   status=max(r["status"] for r in runs), endpoints_sha256=b.digest(old))
    return summary, old, reductions


def write_csv(path, rows):
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def save(out, summary, old, reductions):
    out.mkdir()
    (out / "endpoints.json").write_bytes(old)
    for row in summary["runs"]:
        name = row["preset"]
        folder = out / name
        folder.mkdir()
        for stem, data in zip(("coverage", "reduction"), reductions[name], strict=True):
            (folder / f"{stem}.json").write_bytes(b.pretty(data))
        coverage, _ = reductions[name]
        processes = [{k: v for k, v in p.items()
                      if row["tail_eligible"] or not k.endswith(("_p50_ms", "_p99_ms"))}
                     for p in coverage["processes"]]
        write_csv(folder / "active_processes.csv", processes)
        write_csv(folder / "build_and_space.csv", row["build_and_space"])
        if row["tail_eligible"]:
            write_csv(folder / "operating_points.csv", row["operating_points"])
            for unit in ("pairs", "blocks"):
                write_csv(folder / f"p99_{unit}.csv", row["p99"][unit])
    (out / "summary.json").write_bytes(b.pretty(summary))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", default="both", choices=("both", *b.INDEX))
    parser.add_argument("--out", type=Path, help="new directory for JSON and CSV tables")
    args = parser.parse_args(argv)
    names = list(b.INDEX) if args.study == "both" else [args.study]
    try:
        summary, old, reductions = replay(names)
        if args.out is not None:
            save(args.out, summary, old, reductions)
        print(json.dumps(summary, sort_keys=True, allow_nan=False))
        return summary["status"]
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError,
            EOFError, zlib.error, OSError) as exc:
        print(json.dumps(dict(status=2, studies=names, failure_type=type(exc).__name__,
                              evidence="invalid or output failed")))
        return 2


if __name__ == "__main__":
    sys.exit(main())
