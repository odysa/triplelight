#!/usr/bin/env python3
"""Publish complete result sizes and cumulative worker peaks separately from typed checks."""
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median_low

from audit import status
import audit_pack as evidence
from audit_pack import LIMITS, encoded, parse, require, uint
from prepare import digest


def known(mode, outcome):
    """Map only paths that expose the total size after complete computation."""
    return (isinstance(outcome, list) or
            (mode in ("jena", "ids") and outcome == "unsupported_bnode") or
            (mode == "ids" and outcome in ("oversized_rows", "oversized_bytes")))


def size(mode, sample, outcome):
    if not known(mode, outcome):
        return None
    if mode == "http":
        return outcome[0]
    require(not sample.get("aborted") and "worker_exit" not in sample, "interrupted worker")
    if outcome == "unsupported_bnode":
        require(uint(sample["bytes"], 1) and sample["bytes"] <= LIMITS["max_bytes"], "missing complete body")
    if outcome in ("oversized_rows", "oversized_bytes"):
        require("bytes" not in sample, "partial result")
    return sample["id_rows" if mode == "ids" else "jena_rows"]


def extract(pack, root):
    def ledger(name):
        raw = (root / name).read_bytes()
        require(digest(raw) == pack["inputs_sha256"][name] and raw.endswith(b"\n"), "wrong private ledger")
        return [parse(line) for line in raw.splitlines()]

    rows = ledger("samples.jsonl")
    selected = evidence.ordered(pack["suite"])
    modes = pack["modes"]
    require([r.get("mode", "jena") for r in rows] == [m for m in modes for _ in selected], "mode order")
    workers = [] if "jena" in modes else ledger("cgroups.jsonl")
    series = {}
    for mode, entry in modes.items():
        samples = [r for r in rows if r.get("mode", "jena") == mode]
        projected = evidence.project(samples, selected, mode)
        require(evidence.same(projected["outcomes"], entry["outcomes"]) and projected["starts"] == entry["starts"],
                "attempts differ from pack")
        counts = [size(mode, r, entry["outcomes"][r["case"]]) for r in samples]
        series[mode] = {"row_counts": counts}
        if mode != "jena":
            leaves = [w for w in workers if w["mode"] == mode]
            stops = evidence.segments(leaves, samples, pack["budgets"]["cgroup_v2"])
            require(evidence.same(stops, entry["segments"]), "worker ledger differs from pack")
            series[mode].update(ready_peak_bytes=[w["ready"]["peak_bytes"] for w in leaves],
                                sampled_peak_bytes=[r["cgroup"]["peak_bytes"] for r in samples])
    return series


def peaks(entry, series):
    """Worker-local high-water marks can carry over from unrelated earlier queries."""
    samples, ready = series["sampled_peak_bytes"], series["ready_peak_bytes"]
    require(len(samples) == len(entry["outcomes"]) and len(ready) == entry["starts"], "peak lengths")
    marks = []
    worker, previous = 0, None
    for key, peak in zip(entry["outcomes"], samples):
        if previous is None:
            previous = ready[worker]
            require(uint(previous, 1), "startup peak")
        stop = entry["segments"][worker]
        require(uint(peak, previous) and peak <= stop["peak_bytes"], "peak outside worker history")
        marks.append((peak, peak > previous))
        if key == stop["last"]:
            worker += 1
            previous = None
        else:
            previous = peak
    return marks


def aggregate(rows):
    counts = [n for _, n, _ in rows if n is not None]
    typed = [n for name, n, _ in rows if name == "ok"]
    result = dict(attempts=len(rows), known_counts=len(counts), known_rows=sum(counts) if counts else None,
                  typed_fingerprints=len(typed), typed_rows=sum(typed),
                  median_low_known_rows=median_low(counts) if counts else None,
                  max_known_rows=max(counts, default=None))
    peaks = [mark for _, _, mark in rows if mark is not None]
    if peaks:
        raised = [n for n, increased in peaks if increased]
        result.update(max_sampled_worker_peak_bytes=max(n for n, _ in peaks),
                      raised_worker_peak=len(raised), max_raised_worker_peak_bytes=max(raised, default=None))
    return result


def summarize(mode, entry, series):
    counts = series["row_counts"]
    fields = {"row_counts"} if mode == "jena" else {"row_counts", "ready_peak_bytes", "sampled_peak_bytes"}
    require(series.keys() == fields and isinstance(counts, list) and len(counts) == len(entry["outcomes"]),
            "wrong count series")
    marks = [None] * len(counts) if mode == "jena" else peaks(entry, series)
    rows, groups = [], defaultdict(list)
    for value, n, mark in zip(entry["outcomes"].values(), counts, marks, strict=True):
        if not known(mode, value):
            require(n is None, "unknown count must be null")
        else:
            require(uint(n) and (n > LIMITS["max_rows"]) == (value == "oversized_rows"), "invalid result size")
            if isinstance(value, list):
                require(n == value[0], "typed row count mismatch")
            if value == "unsupported_bnode":
                require(n > 0, "blank-node rejection on an empty answer")
        rows.append((status(value), n, mark))
        groups[status(value)].append(rows[-1])
    return dict(series=series, totals=aggregate(rows), by_status={k: aggregate(g) for k, g in groups.items()})


def build(raw, source):
    """Derive the same public report from either a private directory or the published series."""
    pack = parse(raw)
    evidence.validate(pack)
    if isinstance(source, Path):
        series = extract(pack, source)
    else:
        series = {m: v["series"] for m, v in source["modes"].items()}
    modes = {m: summarize(m, entry, series[m]) for m, entry in pack["modes"].items()}
    return dict(format="wdbench-counts-v1", pack_sha256=digest(raw), graph=pack["graph"], suite=pack["suite"],
                limits=pack["limits"], budgets=pack["budgets"], modes=modes)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("extract", help="check the private ledgers and produce a public sidecar")
    create.add_argument("pack", type=Path)
    create.add_argument("campaign", type=Path)
    create.add_argument("output", type=Path)
    check = commands.add_parser("check", help="recheck public alignment, boundaries and totals")
    check.add_argument("pack", type=Path)
    check.add_argument("sidecar", type=Path)
    args = parser.parse_args(argv)
    try:
        raw = args.pack.read_bytes()
        if args.command == "extract":
            output = build(raw, args.campaign)
            with args.output.open("xb") as f:
                f.write(encoded(output))
        else:
            saved = parse(args.sidecar.read_bytes())
            require(evidence.same(saved, build(raw, saved)), "inconsistent count evidence")
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        parser.error("invalid campaign, pack, count sidecar or output")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
