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
FOLLOWUP = {
    "both": ("large", "both", "off", "off"),
    "byte-narrow": ("large", "byte-narrow", "off", "off"),
    "fan": ("large", "fan", "off", "off"),
    "paired": ("large", "fan", "pair", "off"),
    "lists": ("large", "fan", "pair", "lists"),
    "compact": ("large", "fan", "pair", "compact"),
}
TILES = {
    "reseek": ("large", "fan", "pair", "compact", "524288", "seek", "off"),
    "global": FOLLOWUP["compact"],
    "cursor": ("large", "fan", "pair", "compact", "524288", "cursor", "off"),
    "rows": ("large", "fan", "pair", "compact", "524288", "cursor", "rows"),
    "gaps": ("large", "fan", "pair", "compact", "524288", "cursor", "gaps"),
    "pull": ("large", "fan", "pair", "compact", "524288", "pull", "gaps"),
    "table": ("large", "fan", "pair", "compact", "524288", "table", "gaps"),
}
PREFIX = {
    "old": ("off", "off"),
    **{
        kind: ("all", "fan", "pair", "compact", "off", "cursor", "off", kind)
        for kind in ("mask", "cached", "walk", "pull", "table")
    },
    "tile": ("all", "fan", "pair", "compact", "524288", "cursor"),
}
FIXED = (315, 280, 290, 295, 300, 345)
FIXED_DIGEST = "e1e3d80704caf30adad2ca74039e6140e1ef221bb54cb7b6089ff681ef27cd36"
PANELS = {
    "a28": (ARMS, (305, 315, 447, 189)),
    "a31": (FOLLOWUP, (305, 447, 189, 275, 0)),
    "a34": (TILES, (305, 447, 275)),
    "a36": (PREFIX, FIXED),
}
PROOF = (305, 285, 320, 315, 447, 275, 361, 189, 0, 103)
CHECK = ("rows", "fold", "decoded", "read_bytes", "sorted", "buffered")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def jobs(panel):
    """Rotate transport arms, optionally bracketing with the slow control."""
    arms, timed = PANELS[panel]
    for arm in arms:
        broad = panel == "a31" or arm in ("carry", "map", "both")
        slots = timed + (361,) if panel == "a34" else (PROOF if broad else timed)
        yield "proof", 0, arm, slots
    control = {"a28": "old", "a34": "reseek", "a36": "old"}.get(panel)
    if control:
        yield "timed", 0, control, timed
    ordered = [a for a in arms if a != control]
    for cycle in range(len(ordered)):
        for arm in ordered[cycle:] + ordered[:cycle]:
            yield "timed", cycle + 1, arm, timed
    if control:
        yield "timed", len(ordered) + 1, control, timed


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


def execute(binary, image, mode, settings, arguments, *, source=None, fork=None, lane=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TL_SUCCINCT_")}
    for key, value in zip(("SWEEP", "ROUTE", "SPILL", "POS", "TILE", "STEP", "OWNERS", "SELECT"), settings):
        env[f"TL_SUCCINCT_{key}"] = value
    if source is not None:
        env["TL_SUCCINCT_SOURCE"] = source
    if fork is not None:
        env["TL_SUCCINCT_FORK_SCAN"] = fork
    if lane is not None:
        env["TL_SUCCINCT_LANE_SCAN"] = lane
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


def generate(binary, image, packet, output, panel):
    require(digest(image) == IMAGE, "wrong immutable image")
    slots, subset = (FIXED, FIXED_DIGEST) if panel == "a36" else (PROOF, CASES)
    if packet is None:
        with RESULT.with_name(f"transport-{panel}.jsonl").open() as source:
            saved = json.loads(source.readline())["cases"]
        require(sha256(json.dumps(saved, sort_keys=True).encode()).hexdigest() == subset,
                "stored query subset changed")
        queries = {int(i): item[0] for i, item in saved.items()}
        expected = {int(i): item[1] for i, item in saved.items()}
    else:
        expected, queries = packet / "expected.json", packet / "queries.json"
        require(digest(expected) == EXPECTED and digest(queries) == QUERIES, "packet changed")
        queries = json.loads(queries.read_text())
        expected = json.loads(expected.read_text())
    header = {
        "format": f"transport-{panel}", "image": IMAGE, "dump": DUMP, "cache": "uncontrolled",
        "arch": platform.machine(), "system": platform.system(), "sha256": digest(binary),
        "queries": QUERIES, "answers": EXPECTED, "image_bytes": image.stat().st_size,
        "cases": {i: [queries[i], expected[i]] for i in slots},
    }
    with output.open("x") as stream:
        print(json.dumps(header, sort_keys=True), file=stream, flush=True)
        for mode, cycle, arm, slots in jobs(panel):
            args = [spec(i, queries[i]) for i in slots]
            settings = PANELS[panel][0][arm]
            item = execute(binary.resolve(), image, mode, settings, args)
            item.update(mode=mode, cycle=cycle, arm=arm)
            print(json.dumps(item, sort_keys=True), file=stream, flush=True)


def audit(path, panel='a28'):
    header, *items = [json.loads(line) for line in path.read_text().splitlines()]
    require(header["format"] == f"transport-{panel}" and header["image_bytes"] == 32695584, header)
    require(header["image"] == IMAGE and header["dump"] == DUMP, "image or dump")
    require(header["queries"] == QUERIES and header["answers"] == EXPECTED, "input hashes")
    subset = FIXED_DIGEST if panel == "a36" else CASES
    require(sha256(json.dumps(header["cases"], sort_keys=True).encode()).hexdigest() == subset,
            "independent packet subset changed")
    if panel != "a36":
        require(header["cases"]["0"][1]["sha256"] == DUMP, "SPO hash")
    arms, timed = PANELS[panel]
    by_arm = {arm: [] for arm in arms}
    controls = {}
    for job, item in zip(jobs(panel), items, strict=True):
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
    print("arm,processes,median_cpu_s,peak_rss," + ",".join(f"slot_{i}_ms" for i in timed))
    for arm, rounds in by_arm.items():
        medians = [median(int(x["rows"][k]["ns"]) / 1e6 for x in rounds) for k in range(len(timed))]
        print(arm, len(rounds), round(median(r["cpu_s"] for r in rounds), 4),
              max(r["rss"] for r in rounds), *(round(x, 3) for x in medians), sep=",")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--replay", metavar=("BINARY", "IMAGE"), nargs=2, type=Path)
    group.add_argument("--generate", metavar=("BINARY", "IMAGE", "PACKET"), nargs=3, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--study", choices=PANELS, default="a28")
    args = parser.parse_args()
    args.output = args.output or RESULT.with_name(f"transport-{args.study}.jsonl")
    if args.generate:
        generate(*args.generate, args.output, args.study)
    if args.replay:
        generate(*args.replay, None, args.output, args.study)
    audit(args.output, args.study)
