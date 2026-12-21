"""Archive local journals or recompute every published table without engine installs."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import io
import json
import math
from pathlib import Path
from statistics import median

from audit import audit_equality, audit_panel, references
from prepare import CASES, SIZES, require
from trial import BINS, PINS


EQ = ("ref", "main", "system", "main-ask", "system-ask")
MODES = (*BINS, "ask")


def read(root):
    def log(name):
        return [json.loads(line) for line in (root / (name + ".jsonl")).read_bytes().splitlines()]

    data = {str(n): dict(trial=log(f"trial-{n}"), ask=log(f"ask-{n}"), ref=log(f"ref-{n}"),
                         relations=json.loads((root / f"relations-{n}.json").read_bytes())) for n in SIZES}
    data["equality"] = {key: log("eq-" + key) for key in EQ}
    return data


def build_summary(builds, count):
    first, second = builds
    require(first["files"] == second["files"], "mirrored stores changed")
    files = {name: info["bytes"] for name, info in first["files"].items()}
    seconds = median(b["wall_s"] for b in builds)
    return dict(files=files, bytes=sum(files.values()), bytes_per_triple=round(sum(files.values()) / count, 4),
                triples_per_s=round(count / seconds), median_s=round(seconds, 6),
                peak_rss=max(b["peak_rss_bytes"] for b in builds),
                peak_sampled=max(b["peak_sampled_allocated_bytes"] for b in builds),
                peak_sampled_excess=max(b["peak_sampled_allocated_bytes"] - b["allocated_bytes"] for b in builds))


def stats(records, mode):
    complete = [x for x in records if x["verdict"] == "verified"]
    times = sorted(x[mode + "_ns"] for x in complete)
    output = dict(attempts=len(records), statuses=dict(Counter(x["verdict"] for x in records)))
    if times:
        output["latency_us"] = {f"p{p}": times[math.ceil(len(times) * p / 100) - 1] / 1000 for p in (50, 95, 99)}
        output["verified_per_success_clock_s"] = round(1e9 * len(complete) / sum(times), 3)
    if all("wall_ns" in x for x in records):
        output["verified_per_all_wall_s"] = round(1e9 * len(complete) / sum(x["wall_ns"] for x in records), 3)
    return output


def pairs(scale, mode, phase, records, table):
    groups = {}
    for q in CASES:
        if mode == "ask" and not q.startswith("q12"):
            continue
        paired = [r for r in records if r["query"] == q]
        require([r["block"] for r in paired] == [0, 1, 2, 3], "unbalanced assignment")
        fields = [scale, mode, phase, q]
        for row in paired:
            fields.extend([row["verdict"], row.get(mode + "_ns", ""), row.get("wall_ns", "")])
        if all(r["verdict"] == "verified" for r in paired):
            a, b, c, d = [r[mode + "_ns"] for r in paired]
            groups[q] = (b + c) / (a + d)
        table.writerow([*fields, round(groups[q], 6) if q in groups else ""])
    return dict(pairs=len(groups), faster=sum(t < 1 for t in groups.values()),
                slower=sum(t > 1 for t in groups.values()),
                median_ratio=round(median(groups.values()), 6) if groups else None,
                regressions={k: round(t, 6) for k, t in groups.items() if t > 1})


def panel(data, scale, table):
    answers, checks = references(data)
    fixed, builds, workers = audit_panel(data, False, answers)
    extra, ask_builds, ask_workers = audit_panel(data, True, answers)
    require([x["files"] for x in builds] == [x["files"] for x in ask_builds], "ASK snapshot differs")
    graph = data["trial"][0]["graph"]
    require(graph["scale"] == scale, "scale changed")
    result = dict(triples=graph["triples"], checks=checks, storage={}, modes={})
    for name in PINS:
        result["storage"][name] = build_summary([x for x in builds if x["engine"] == name], graph["triples"])
    for mode in MODES:
        results = {"rss": {}}
        for name in PINS:
            segments = [segment["peak_rss_bytes"] for worker in workers + ask_workers
                        if worker["mode"] == mode and worker["engine"] == name for segment in worker["segments"]]
            results["rss"][name] = max(segments) if all(segments) else None
        for phase in ("prime", "repeat"):
            rows = [x for x in fixed + extra if x["mode"] == mode and x["phase"] == phase]
            paired = pairs(scale, mode, phase, rows, table)
            arm = {k: stats([x for x in rows if x["engine"] == k], mode) for k in PINS}
            results[phase] = dict(arm, comparison=paired)
        result["modes"][mode] = results
    return result


def summarize(data, source):
    require(set(data) == {"equality", *map(str, SIZES)} and set(data["equality"]) == set(EQ),
            "wrong cohort")
    output = io.StringIO()
    table = csv.writer(output, lineterminator="\n")
    table.writerow(["scale", "mode", "pass", "query", *[f"{arm}_{field}"
                    for arm in ("main0", "system1", "system2", "main3")
                    for field in ("status", "ns", "wall_ns")], "system_over_main"])
    panels, releases, queries = {}, [], []
    for size in SIZES:
        info = data[str(size)]
        panels[str(size)] = panel(info, size, table)
        releases.append(info["trial"][1]["releases"])
        queries.append(info["trial"][0]["graph"]["upstream"]["queries"])
    require(all(x == releases[0] for x in releases) and all(x == queries[0] for x in queries), "cross-scale drift")
    equality = audit_equality(data["equality"], data[str(SIZES[0])])
    result = dict(observations_sha256=sha256(source).hexdigest(), panels=panels, equality=equality)
    return {"summary.json": (json.dumps(result, indent=2, sort_keys=True) + "\n").encode(),
            "cases.csv": output.getvalue().encode()}


def save(root, journals):
    raw = json.dumps(read(journals), separators=(",", ":"), sort_keys=True).encode()
    receipt = gzip.compress(raw, mtime=0)
    files = summarize(json.loads(raw), receipt)
    root.mkdir()
    for name, contents in {"observations.json.gz": receipt, **files}.items():
        (root / name).write_bytes(contents)


def verify(root):
    receipt = (root / "observations.json.gz").read_bytes()
    for name, contents in summarize(json.loads(gzip.decompress(receipt)), receipt).items():
        require((root / name).read_bytes() == contents, "stale " + name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seal", type=Path, help="private journals to publish")
    args = parser.parse_args()
    if args.seal:
        save(args.output, args.seal)
    verify(args.output)
