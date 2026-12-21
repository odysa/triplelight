#!/usr/bin/env python3
"""Replay physical POS grants, file identities, issue clocks and counterbalanced panels."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

from check_pool import line, reference
from check_vector import Scatter, simulate
from dyadic_model import Aligned, adversaries
from dyadic_trial import MODES, REVISION, TIMED, VERSION, panels
from output_trial import EXTENTS, VECTORS, cases
from pos_stream import CONTROLS
from stream_certificate import require


def clock(row):
    event, = [s for s in row["events"] if s.startswith("pos_vector_time ")]
    fields = dict(token.split("=") for token in event.split()[1:])
    observed = {k: int(fields[k]) for k in ("issue_ns", "emit_ns", "longest")}
    require(0 <= observed["issue_ns"] <= observed["emit_ns"] <= row["wall_ns"]
            and line("vector_time", observed) == event, "invalid vector clock")
    return observed, event


def observation(row, spec, layouts, cache):
    """Identical event tapes need only one structural verification, regardless of clock values."""
    mode = row["mode"]
    if not spec[1] or mode not in VECTORS + EXTENTS:
        return simulate(row, spec, layouts)
    timing, event = clock(row)
    key = row["graph"], row["case"], mode, tuple(
        None if s == event else s for s in row["events"])
    if key not in cache:
        writer = Aligned(mode) if mode in EXTENTS else Scatter(mode)
        value = simulate(row, spec, layouts, writer=writer, diagnostics=(event,))
        cache[key] = value, writer.longest
    value, longest = cache[key]
    require(timing["longest"] == longest, "unexpected maximum vector length")
    return dict(value, peak_rss=row["peak_rss_bytes"], **timing)


def record(total, sample):
    for k in ("runs", "writes", "emitted", "wall_ns", "issue_ns", "emit_ns"):
        total[k] += sample.get(k, 0)
    for k in ("inserted", "moved", "total"):
        total[k] += sample["copies"][k]
    if "vector" in sample:
        vector = sample["vector"]
        for k in ("pages", "spans", "segments", "submissions", "partial",
                  "interrupted", "fallback", "bytes"):
            total[k] += vector[k]
        total["longest"] = max(total["longest"], sample["longest"])
    total["peak_rss"] = max(total["peak_rss"], sample["peak_rss"])


def summarize(setup):
    require(setup["kind"] == "setup" and setup["version"] == VERSION
            and setup["revision"] == REVISION and set(setup["snapshots"]) == set(CONTROLS),
            "wrong aligned capture")
    return {graph + "/" + spec[0]: spec for graph in CONTROLS
            for spec in reference(graph, setup["snapshots"][graph])}


def check(folder):
    layouts, cache, initial = set(), {}, None
    reports, controls = {}, {}
    for panel, modes in panels():
        raw = gzip.decompress((folder / f"{panel}.jsonl.gz").read_bytes())
        data = iter(map(json.loads, raw.splitlines()))
        setup = next(data)
        if initial is None:
            specs = summarize(setup)
            initial = setup
        require(setup == initial, "changed measured inputs, binary or boot")
        outputs = vetoes = 0
        totals = {mode: Counter() for mode in modes}
        for tags in cases(modes):
            row = next(data)
            require(row["kind"] == "output" and all(row[k] == v for k, v in tags.items())
                    and row["returncode"] == 0 and "failure" not in row
                    and row["wall_ns"] > 0 and row["peak_rss_bytes"] > 0, "failed worker")
            key, mode = row["graph"] + "/" + row["case"], row["mode"]
            spec = specs[key]
            require(row["files"] == spec[1], "changed output digest, length or veto")
            observed = observation(row, spec, layouts, cache)
            if observed is None:
                vetoes += 1
                continue
            outputs += 1
            record(totals[mode], dict(observed, wall_ns=row["wall_ns"]))
            if panel == "controls":
                vector = observed.get("vector", {})
                controls.setdefault(key, {})[mode] = dict(
                    writes=observed["writes"], copies=observed["copies"]["total"],
                    views=vector.get("segments"), longest=observed.get("longest"))
        require(next(data) == dict(kind="complete", stable=True, failed=0)
                and next(data, None) is None, "incomplete vector panel")
        reports[panel] = dict(outputs=outputs, vetoes=vetoes, sha256=sha256(raw).hexdigest(),
                              totals=totals)
    require(len(layouts) == 1, "changing metadata size")
    times = {}
    for mode in TIMED:
        series = [r["totals"][mode] for name, r in reports.items() if name != "controls"]
        times[mode] = {k: [r[k] for r in series]
                       for k in ("issue_ns", "emit_ns", "wall_ns", "submissions", "bytes")}
    wins = {mode: dict(wins=sum(x[mode]["writes"] < x["auto"]["writes"] for x in controls.values()),
                       losses=sum(x[mode]["writes"] > x["auto"]["writes"] for x in controls.values()))
            for mode in MODES}
    summary = dict(outputs=sum(r["outputs"] for r in reports.values()),
                   vetoes=sum(r["vetoes"] for r in reports.values()), metadata=dict(layouts.pop()),
                   totals=reports["controls"]["totals"], comparisons=wins, repeated=times)
    return dict(summary=summary, panels=reports, controls=controls, adversaries=adversaries())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    report = check(args.path)
    if args.details:
        with args.details.open("x") as output:
            json.dump(report, output, separators=(",", ":"))
    print(json.dumps(report["summary"], indent=2))
