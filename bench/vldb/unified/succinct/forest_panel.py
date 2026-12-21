"""Same-executable support and bulk traversal controls, with verified sinks."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import platform
from statistics import median
import subprocess

from evidence import DUMPS, RESULTS, require
from transport_panel import CASES, IMAGE, PROOF, RESULT, digest, execute, spec

PILOTS = {
    "columns": ("off", "off"),
    "matrix": ("off", "all"),
    "intern": ("direct", "all"),
    "positive": ("positive", "all"),
    "scalar": ("cover", "off"),
    "cover": ("cover", "all"),
}
SPLIT = ("matrix", "positive", "cover")
OPTIONS = ("fan", "pair", "compact")
FIXED = (305, 315, 447, 189, 275, 0)
PILOT_FILE = RESULTS / "forest-a38-pilot.jsonl"
SPLIT_FILE = RESULTS / "forest-a38-split.jsonl"


def run_order(arms):
    for r in range(len(arms)):
        for slot, arm in enumerate(arms[r:] + arms[:r]):
            yield r, slot, arm


def header(driver, kind):
    return {"format": f"forest-a38-{kind}", "binary": digest(driver),
            "arch": platform.machine(), "system": platform.system(), "cache": "uncontrolled"}


def put(output, row):
    print(json.dumps(row, separators=(",", ":"), sort_keys=True), file=output, flush=True)


def check_header(row, kind):
    require(row["format"] == f"forest-a38-{kind}" and row["cache"] == "uncontrolled", row)
    require(len(bytes.fromhex(row["binary"])) == 32 and row["arch"] and row["system"], row)


def record_pilot(driver, data, output):
    with output.open("x") as out:
        put(out, header(driver, "pilot"))
        for name, (n, expected) in DUMPS.items():
            path = data / f"l4-pilot-{name}/rows.bin"
            require(digest(path) == expected, path)
            for cycle, slot, arm in run_order(list(PILOTS)):
                forest, sweep = PILOTS[arm]
                env = {
                    "TL_SUCCINCT_BUILD": "fused", "TL_SUCCINCT_SEEK": "pair",
                    "TL_SUCCINCT_FOREST": forest, "TL_SUCCINCT_SWEEP": sweep,
                    **{f"TL_SUCCINCT_{k}": v for k, v in zip(("ROUTE", "SPILL", "POS"), OPTIONS)},
                }
                process = subprocess.run([driver, f"@{path}", str(n), "256"], text=True,
                                         env=env, capture_output=True)
                put(out, {"graph": name, "cycle": cycle, "slot": slot, "arm": arm,
                          "exit": process.returncode, "stderr": process.stderr,
                          "rows": process.stdout.splitlines()})
                require(process.returncode == 0, process.stderr)


def pilot_rows(lines):
    metadata = dict(kv.split("=") for line in lines[:2] for kv in line.split()[1:])
    values = {}
    for row in csv.DictReader(io.StringIO("\n".join(line for line in lines if not line.startswith("#")))):
        name = row.pop("operation")
        require(name not in values, name)
        values[name] = {k: int(v) for k, v in row.items()}
    require(len(values) == 24, "missing metrics")
    return metadata, values


def audit_pilot(path):
    with (RESULTS / "forest-a37.csv").open() as fp:
        expected = {(r["fixture"], r["mode"]): int(r["image"]) for r in csv.DictReader(fp)}
    with path.open() as fp:
        check_header(json.loads(next(fp)), "pilot")
        for graph, (n, _) in DUMPS.items():
            results, answers, counters = {}, {}, {}
            for cycle, slot, arm in run_order(list(PILOTS)):
                item = json.loads(next(fp))
                require((item["graph"], item["cycle"], item["slot"], item["arm"]) ==
                        (graph, cycle, slot, arm), item)
                require(item["exit"] == 0 and not item["stderr"], item)
                meta, values = pilot_rows(item["rows"])
                require(int(meta["image"]) == expected[graph, PILOTS[arm][0]], item)
                require(int(meta["n"]) == n and meta["metered"] == "true", item)
                total = 0
                for op, entry in values.items():
                    if op.startswith("scan_"):
                        require(entry["matched"] == entry["decoded"] == n and entry["calls"] == 1, op)
                        total += entry["ns"]
                    else:
                        require(entry["calls"] == 256, op)
                    require(answers.setdefault(op, entry["matched"]) == entry["matched"], op)
                    stable = [entry[key] for key in ("read_bytes", "sorted", "buffered", "decoded")]
                    require(counters.setdefault((arm, op), stable) == stable, op)
                    require(0 <= entry["p50_ns"] <= entry["p95_ns"] <= entry["p99_ns"] <= entry["ns"], op)
                results.setdefault(arm, []).append(total)
            print(graph, {arm: round(median(v) / 1e6, 3) for arm, v in results.items()})
        require(next(fp, None) is None, "unexpected pilot")


def split_jobs():
    for arm in SPLIT:
        yield "proof", 0, 0, arm, PROOF
    for cycle, slot, arm in run_order(SPLIT):
        yield "timed", cycle, slot, arm, FIXED


def cases():
    with RESULT.open() as fp:
        saved = json.loads(next(fp))["cases"]
    require(sha256(json.dumps(saved, sort_keys=True).encode()).hexdigest() == CASES, "cases")
    return {int(i): value for i, value in saved.items()}


def images():
    with (RESULTS / "forest-a37.csv").open() as fp:
        expected = {r["mode"]: r["sha256"] for r in csv.DictReader(fp) if r["fixture"] == "split"}
    require(expected["off"] == IMAGE, "split digest")
    return {arm: expected[PILOTS[arm][0]] for arm in SPLIT}


def record_split(binary, paths, output):
    inputs = cases()
    for arm, digest_value in images().items():
        require(digest(paths[arm]) == digest_value, arm)
    with output.open("x") as fp:
        put(fp, {**header(binary, "split"), "images": images(), "cases": CASES})
        for mode, cycle, slot, arm, selected in split_jobs():
            arguments = [spec(i, inputs[i][0]) for i in selected]
            result = execute(binary, paths[arm], mode, ("all", *OPTIONS), arguments)
            put(fp, {"mode": mode, "cycle": cycle, "slot": slot, "arm": arm, **result})
            require(result["exit"] == 0, result)


def audit_split(path):
    inputs = cases()
    meters, totals = {}, {}
    with path.open() as fp:
        info = json.loads(next(fp))
        check_header(info, "split")
        require(info["images"] == images() and info["cases"] == CASES, info)
        for mode, cycle, slot, arm, selected in split_jobs():
            entry = json.loads(next(fp))
            require((entry["mode"], entry["cycle"], entry["slot"], entry["arm"]) ==
                    (mode, cycle, slot, arm), entry)
            require(entry["exit"] == 0 and not entry["stderr"] and entry["rss"] > 0, entry)
            require(entry["cpu_s"] > 0 and entry["wall_ns"] > 0, entry)
            for i, row in zip(selected, entry["rows"], strict=True):
                query, expected = inputs[i]
                require(int(row["slot"]) == i and int(row["order"]) == int(spec(i, query).split(":")[1]), row)
                require(int(row["rows"]) == int(row["decoded"]) == expected["rows"], row)
                require(int(row["fold"]) == expected["fold"] and int(row["ns"]) > 0, row)
                require(row["sha256"] == (expected["sha256"] if mode == "proof" else ""), row)
                counts = [int(row[k]) for k in ("read_bytes", "sorted", "buffered")]
                require(meters.setdefault((arm, i), counts) == counts, row)
            if mode == "timed":
                totals.setdefault(arm, []).append(entry["cpu_s"])
        require(next(fp, None) is None, "unexpected split")
        print("split", {arm: round(median(v), 4) for arm, v in totals.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--split", nargs=3, type=Path, metavar=("MATRIX", "POSITIVE", "COVER"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not any((args.driver, args.data, args.split, args.output)):
        audit_pilot(PILOT_FILE)
        audit_split(SPLIT_FILE)
    elif not args.driver or not args.output or bool(args.data) == bool(args.split):
        parser.error("replay needs driver, output and one of --data or --split")
    elif args.data:
        record_pilot(args.driver, args.data, args.output)
        audit_pilot(args.output)
    else:
        record_split(args.driver, dict(zip(SPLIT, args.split)), args.output)
        audit_split(args.output)
