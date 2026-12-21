#!/usr/bin/env python3
"""Two mirrored starts for weighted p+ diagnostics, one process per cell."""

from collections import defaultdict
import argparse
import gzip
import json
from pathlib import Path
import platform
import re
from statistics import median
import subprocess
import sys

from ledger import digest, REAL, schedule

GRAPHS = ("complete", "layers", "shift", "islands", "chain", "sparse")
LAYOUTS = ("flat", "balanced", "runs", "runs-forward", "runs-reverse")
RECT_GRAPHS = ("square", "layers", "shift", "islands", "chain", "sparse", "flip", "skew")
RECT_LAYOUTS = ("runs-reverse", "classes-reverse", "vertical-reverse",
                "horizontal-reverse", "best-reverse")


def parse(output, graph, turn):
    records = []
    for line in output.splitlines():
        fields = dict(item.split("=", 1) for item in line.split())
        if graph in REAL:
            fields.pop("ns", None)
        records.append({k: int(v) if v.isdigit() else v for k, v in fields.items()})
    info = records.pop(0)
    queries = ["one", "both", "right"]
    if graph == "islands":
        queries.append("disconnected")
    order = ["search", "quotient"][::1 if turn == 0 else -1]
    if [(r["query"], r["method"]) for r in records] != [(q, m) for q in queries for m in order]:
        raise ValueError("query sequence changed")
    for row in records:
        if row["method"] == "quotient" and (row["decoded"] or row["bound"] > 256 << 20):
            raise ValueError("direct traversal exceeded row or scratch bound")
        if row["query"] == "disconnected" and (row["answer"] or row.get("batches")):
            raise ValueError("negative witness was not retired")
    return dict(info=info, records=records)


def attempt(args, graph, turn, layout):
    command = [args.exe, layout, graph, str(turn)]
    if graph in REAL:
        command.append(args.sources / f"l4-pilot-{graph}" / "rows.bin")
    elif platform.system() in ("Darwin", "Linux"):
        command = ["/usr/bin/time", "-lp" if platform.system() == "Darwin" else "-v", *command]
    event = dict(key=[graph, turn, layout])
    try:
        process = subprocess.run(command, text=True, capture_output=True, timeout=240)
        event["exit"] = process.returncode
        if process.returncode:
            raise RuntimeError(process.stderr[:1500])
        event.update(parse(process.stdout, graph, turn))
        if graph not in REAL:
            if platform.system() == "Darwin":
                event["process_peak_bytes"] = int(re.search(
                    r"(\d+)\s+maximum resident set size", process.stderr)[1])
            elif platform.system() == "Linux":
                event["process_peak_bytes"] = 1024 * int(re.search(
                    r"Maximum resident set size \(kbytes\):\s*(\d+)", process.stderr)[1])
    except Exception as failure:
        event["error"] = re.sub(r"/[^\s,']+", "<path>", str(failure))[:1600]
    return event


def campaign(args):
    sources = {}
    if args.sources:
        for graph in REAL:
            folder = args.sources / f"l4-pilot-{graph}"
            info = json.loads((folder / "native.json").read_bytes())
            if info["dump_sha256"] != digest(folder / "rows.bin"):
                raise ValueError("source digest changed")
            sources[graph] = info
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"],
                                       cwd=Path(__file__).parent, text=True).strip()
    graphs, layouts = (RECT_GRAPHS, RECT_LAYOUTS) if args.rectangles else (GRAPHS, LAYOUTS)
    manifest = dict(schema="reach-1", graphs=[*graphs, *sources], layouts=layouts,
                    turns=2, sources=sources, revision=revision,
                    executable=digest(args.exe), driver=digest(Path(__file__)),
                    common=digest(Path(__file__).with_name("ledger.py")),
                    compiler="rustc 1.100.0 --edition=2021 -O -D warnings",
                    os=platform.system(), release=platform.release(), machine=platform.machine(),
                    conditions="one local worker, shared CPU, uncontrolled caches, setup charged")
    errors = 0
    with args.out.open("xb") as stream, gzip.GzipFile(
            filename="", mode="wb", fileobj=stream, mtime=0) as out:
        def write(item):
            out.write(json.dumps(item, separators=(",", ":")).encode() + b"\n")
            out.flush()
        write(manifest)
        for graph, turn, layout in schedule(manifest):
            event = attempt(args, graph, turn, layout)
            errors += int("error" in event)
            write(event)
            print(graph, turn, layout, event.get("error", "ok"), flush=True)
        write(dict(errors=errors, unchanged=manifest["executable"] == digest(args.exe)))
    return int(errors > 0)


def summary(path):
    with gzip.open(path, "rb") as raw:
        manifest, *events, footer = map(json.loads, raw)
    if (manifest["schema"] != "reach-1" or footer != {"errors": 0, "unchanged": True}
            or [tuple(e["key"]) for e in events] != list(schedule(manifest))
            or any(e.get("exit") != 0 or "error" in e for e in events)):
        raise ValueError("failed or incomplete study")
    answers = {}
    entries = defaultdict(list)
    for event in events:
        graph, turn, layout = event["key"]
        if graph in REAL and manifest["sources"][graph]["rows"] != event["info"]["rows"]:
            raise ValueError("real source changed")
        for row in event["records"]:
            key = graph, row["query"]
            if answers.setdefault(key, row["answer"]) != row["answer"]:
                raise ValueError(f"answer mismatch {key}")
            entries[graph, layout, row["query"], row["method"]].append(row)
    out = dict(sha256=digest(path), processes=len(events),
               observations=sum(len(e["records"]) for e in events), cases={})
    for (graph, layout, query, method), rows in entries.items():
        info = {k: v for k, v in rows[0].items() if k not in ("query", "method", "ns")}
        if any(row[k] != v for row in rows for k, v in info.items()):
            raise ValueError("work changed between process starts")
        if graph not in REAL:
            info["median_ns"] = median(row["ns"] for row in rows)
        case = out["cases"].setdefault(graph, {}).setdefault(layout, {})
        case.setdefault(query, {})[method] = info
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--rectangles", action="store_true")
    args = parser.parse_args()
    if args.exe:
        return campaign(args)
    print(json.dumps(summary(args.out), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
