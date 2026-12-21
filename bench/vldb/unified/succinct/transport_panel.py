"""Validate and optionally replay the standalone ten-million-edge sweep panel."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile
import time

IMAGE = "9c28a6c7231dbdf9e728767d0c69e06caef95371aeb0ef974187264279b62eb9"
QUERIES = "82be020c1183b6d765b505e297c75b9646f29bac4a3d53363c6be9196fd70681"
EXPECTED = "2e19a1b6e2004bb4a702c9d4460a856fb595ac96799aaa5751705ae1cf396802"
DUMP = "6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d"
CASES = "2c2b91461124e0f60d8d20f92853bf0bad0c48e9c6bf9406d3c64386c71eb42d"
RESULT = Path(__file__).with_name("results") / "transport-a28.jsonl"
ARMS = {
    "old": ("off", "off"),
    "carry": ("carry", "off"),
    "map": ("large", "off"),
    "twin": ("large", "twin"),
    "byte": ("large", "byte"),
    "narrow": ("large", "narrow"),
    "both": ("large", "both"),
}
PROOF = (305, 285, 320, 315, 447, 275, 361, 189, 0, 103)
TIMED = (305, 315, 447, 189)
CHECK = ("rows", "fold", "decoded", "read_bytes", "sorted", "buffered")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def jobs():
    """Latin rotations among transport arms. Bracket these with old."""
    for arm in ARMS:
        yield "proof", 0, arm, PROOF if arm in ("carry", "map", "both") else TIMED
    yield "timed", 0, "old", TIMED
    ordered = list(ARMS)[1:]
    for cycle in range(len(ordered)):
        for arm in ordered[cycle:] + ordered[:cycle]:
            yield "timed", cycle + 1, arm, TIMED
    yield "timed", len(ordered) + 1, "old", TIMED


def spec(slot, query):
    if set(query) == {"range"}:
        order, prefix, lo, hi = query["range"]
        require(prefix == [] and lo == 0 and hi is None and 0 <= order < 6, query)
        return f"{slot}:{order}"
    require(set(query) == {"scan"}, query)
    s, p, o = query["scan"]
    require(s is None and p is not None and o is None, query)
    # Last maximal bound prefix in contract::ORDERS.
    return f"{slot}:3:{p}"


def execute(binary, image, mode, arm, arguments):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TL_SUCCINCT_")}
    env["TL_SUCCINCT_SWEEP"], env["TL_SUCCINCT_ROUTE"] = ARMS[arm]
    with tempfile.TemporaryFile("w+t") as stdout, tempfile.TemporaryFile("w+t") as stderr:
        start = time.monotonic_ns()
        process = subprocess.Popen([binary, image, mode, *arguments],
                                   stdout=stdout, stderr=stderr, env=env)
        _, status, usage = os.wait4(process.pid, 0)
        elapsed = time.monotonic_ns() - start
        process.returncode = os.waitstatus_to_exitcode(status)
        stdout.seek(0)
        stderr.seek(0)
        return {
            "exit": process.returncode, "stderr": stderr.read(), "wall_ns": elapsed,
            "rss": usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
            "cpu_s": usage.ru_utime + usage.ru_stime, "rows": list(csv.DictReader(stdout)),
        }


def generate(binary, image, packet, output):
    require(digest(image) == IMAGE, "wrong immutable image")
    if packet is None:
        with RESULT.open() as source:
            saved = json.loads(source.readline())["cases"]
        require(sha256(json.dumps(saved, sort_keys=True).encode()).hexdigest() == CASES,
                "stored query subset changed")
        queries = {int(i): item[0] for i, item in saved.items()}
        expected = {int(i): item[1] for i, item in saved.items()}
    else:
        expected, queries = packet / "expected.json", packet / "queries.json"
        require(digest(expected) == EXPECTED and digest(queries) == QUERIES, "packet changed")
        queries = json.loads(queries.read_text())
        expected = json.loads(expected.read_text())
    header = {
        "format": "transport-a28", "image": IMAGE, "dump": DUMP, "cache": "uncontrolled",
        "arch": platform.machine(), "system": platform.system(), "sha256": digest(binary),
        "queries": QUERIES, "answers": EXPECTED, "image_bytes": image.stat().st_size,
        "cases": {i: [queries[i], expected[i]] for i in PROOF},
    }
    with output.open("x") as stream:
        print(json.dumps(header, sort_keys=True), file=stream, flush=True)
        for mode, cycle, arm, slots in jobs():
            args = [spec(i, queries[i]) for i in slots]
            item = execute(binary.resolve(), image, mode, arm, args)
            item.update(mode=mode, cycle=cycle, arm=arm)
            print(json.dumps(item, sort_keys=True), file=stream, flush=True)


def audit(path):
    header, *items = [json.loads(line) for line in path.read_text().splitlines()]
    require(header["format"] == "transport-a28" and header["image_bytes"] == 32695584, header)
    require(header["image"] == IMAGE and header["dump"] == DUMP, "image or dump")
    require(header["queries"] == QUERIES and header["answers"] == EXPECTED, "input hashes")
    require(sha256(json.dumps(header["cases"], sort_keys=True).encode()).hexdigest() == CASES,
            "independent packet subset changed")
    require(header["cases"]["0"][1]["sha256"] == DUMP, "SPO hash")
    by_arm = {arm: [] for arm in ARMS}
    controls = {}
    for job, item in zip(jobs(), items, strict=True):
        mode, cycle, arm, slots = job
        require((item["mode"], item["cycle"], item["arm"]) == job[:3], item)
        require(item["exit"] == 0 and not item["stderr"], item)
        require(item["rss"] > 0 and item["cpu_s"] > 0 and item["wall_ns"] > 0, item)
        for slot, row in zip(slots, item["rows"], strict=True):
            query, expected = header["cases"][str(slot)]
            require(int(row["slot"]) == expected["slot"] == slot, row)
            require(int(row["order"]) == int(spec(slot, query).split(":")[1]), row)
            require(int(row["rows"]) == int(row["decoded"]) == expected["rows"], row)
            require(int(row["fold"]) == expected["fold"], row)
            require(row["sha256"] == (expected["sha256"] if mode == "proof" else ""), row)
            require(int(row["ns"]) > 0, row)
            work = tuple(int(row[k]) for k in CHECK)
            require(min(work) >= 0, row)
            require(controls.setdefault((arm, slot), work) == work, "non-deterministic work")
        if mode == "timed":
            by_arm[arm].append(item)
    print("arm,processes,median_cpu_s,peak_rss," + ",".join(f"slot_{i}_ms" for i in TIMED))
    for arm, rounds in by_arm.items():
        medians = [median(int(x["rows"][k]["ns"]) / 1e6 for x in rounds) for k in range(len(TIMED))]
        print(arm, len(rounds), round(median(r["cpu_s"] for r in rounds), 4),
              max(r["rss"] for r in rounds), *(round(x, 3) for x in medians), sep=",")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--replay", metavar=("BINARY", "IMAGE"), nargs=2, type=Path)
    group.add_argument("--generate", metavar=("BINARY", "IMAGE", "PACKET"), nargs=3, type=Path)
    parser.add_argument("--output", type=Path, default=RESULT)
    args = parser.parse_args()
    if args.generate:
        generate(*args.generate, args.output)
    if args.replay:
        generate(*args.replay, None, args.output)
    audit(args.output)
