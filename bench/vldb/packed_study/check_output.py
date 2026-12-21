#!/usr/bin/env python3
"""Verify actual POS bytes and calls against independently reconstructed completion traces."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from check_pos import input_frames
from output_schedule import ENTRY, POOL, SLOTS, Trace, capacity
from output_trial import MODES, REVISION, SETTINGS, VERSION, cases
from pos_oracle import charge, greedy
from pos_release import SEALS
from pos_stream import CONTROLS, digest, verify
from stream_certificate import require

RESULTS = Path(__file__).resolve().parents[2] / "results"


def original(graph, snapshot):
    replay = json.loads((RESULTS / f"vldb-pos-stream-v1/{graph}.json").read_bytes())
    stats = verify(replay)
    require(replay["snapshot"] == snapshot, "changed source identity")
    raw = gzip.decompress((RESULTS / f"vldb-pos-order-v1/{graph}.jsonl.gz").read_bytes())
    require(digest(raw) == SEALS[graph], "changed reference output")
    data = list(map(json.loads, raw.splitlines()))
    audit, = [r for r in data if r["kind"] == "audit"]
    require(data[1]["files"]["MANIFEST"]["sha256"] == snapshot["manifest_sha256"],
            "changed canonical source")
    frames = input_frames(audit, snapshot["rows"])
    expected = {r["arm"]: r["files"]["pos"] for r in data if r["kind"] == "build"}
    return frames, expected, replay["run"]["raw"].splitlines()[0], stats["placement"]["partial_peak"]


def priced(case, frames, opening, peak):
    share, price = SETTINGS[case]
    q, call = price or (0, 0)
    chosen = greedy(frames, q, call) if share == "share" else set()
    costs = dict(independent=charge(frames, set(), True, q, call),
                 scatter=charge(frames, chosen, False, q, call),
                 ordered=charge(frames, chosen, True, q, call))

    def accepted(arm):
        return price is None or costs[arm]["score"] < costs["independent"]["score"]

    controls = [opening, "pos_price scenario=configured " +
                " ".join(f"{k}={str(accepted(k)).lower()}" for k in ("ordered", "scatter"))]
    for arm, costs_for_arm in costs.items():
        controls.append("pos_cost arm=" + arm + "".join(f" {k}={costs_for_arm[k]}" for k in
                        ("stored", "primary", "extents", "references", "donor", "requests", "score")))
    controls.append(f"pos_placement payload={costs['ordered']['stored']} "
                    f"local={costs['independent']['stored']} partial_peak={peak}")
    trace = Trace(tuple(f.physical for f in frames),
                  tuple((22 if i in chosen else f.local) + ENTRY for i, f in enumerate(frames)))
    schedules = {k: trace.compare(k, capacity(k)) for k in SLOTS}
    runs = {"off": trace.original(), **{str(k): v["dynamic"] for k, v in schedules.items()}}
    winner = min(runs, key=runs.get)
    result = dict(runs=runs, winner=winner, schedules=schedules, admitted=accepted("ordered"))
    events = {}
    for mode in MODES:
        lines = controls.copy()
        if result["admitted"]:
            final = winner if mode == "auto" else mode
            if mode != "off":
                lines.append(f"pos_buffers scenario=configured slots=0 cap={POOL} runs={runs['off']} cuts=0")
                for k in SLOTS if mode == "auto" else (int(mode),):
                    lines.append(f"pos_buffers scenario=configured slots={k} cap={capacity(k)} "
                                 f"runs={runs[str(k)]} cuts={schedules[k]['cuts']}")
                slot = final if final != "off" else 0
                lines.append(f"pos_choice scenario=configured slots={slot} runs={runs[final]}")
            lines.append(f"pos_writes payload_directory={2*runs[final]} header_footer=2")
        events[mode] = lines
    return events, result


def check(path):
    data = iter(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
    setup = next(data)
    require(setup["kind"] == "setup" and setup["version"] == VERSION
            and setup["revision"] == REVISION and set(setup["snapshots"]) == set(CONTROLS),
            "changed campaign")
    reference = {}
    output, summary = {}, Counter()
    for graph in CONTROLS:
        frames, expected, opening, peak = original(graph, setup["snapshots"][graph])
        for case in SETTINGS:
            key = graph + "/" + case
            events, stats = priced(case, frames, opening, peak)
            output[key] = dict(**stats, peak_process_rss={})
            reference[key] = events, dict(pos=expected[case]) if stats["admitted"] else {}
            if stats["admitted"]:
                summary["original_runs"] += stats["runs"]["off"]
                summary["automatic_runs"] += stats["runs"][stats["winner"]]
                summary["no_improvement"] += int(stats["winner"] == "off")
            else:
                summary["vetoed_cases"] += 1
    for tags in cases():
        row = next(data)
        require(row["kind"] == "output" and all(row[k] == v for k, v in tags.items())
                and row["returncode"] == 0 and "failure" not in row
                and row["wall_ns"] > 0 and row["peak_rss_bytes"] > 0, "failed output")
        key = tags["graph"] + "/" + tags["case"]
        label = key + "/" + tags["mode"]
        events, files = reference[key]
        require(row["events"] == events[tags["mode"]], label + " incorrect work accounting")
        require(row["files"] == files, label + " changed output bytes or extra file")
        output[key]["peak_process_rss"][tags["mode"]] = row["peak_rss_bytes"]
        summary["outputs" if files else "vetoes"] += 1
    require(next(data) == dict(kind="complete", stable=True, failed=0)
            and next(data, None) is None, "incomplete campaign")
    return dict(summary=summary, cases=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    verified = check(args.receipt)
    if args.details:
        with args.details.open("x") as stream:
            json.dump(verified, stream, indent=2)
    print(json.dumps(verified["summary"], indent=2))
