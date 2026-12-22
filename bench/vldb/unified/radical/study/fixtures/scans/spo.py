#!/usr/bin/env python3
"""Compare owner-block scheduling and an eager transpose with prior SPO."""

import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pages import CAP, MAX_RAM, attempt, ceil, controls, digest

HERE = Path(__file__).resolve()
SLOT = 4096
BUDGET = 256 << 20


def prior(large):
    tag = "large" if large else "panel"
    path = HERE.parents[3] / "results" / "spans" / "routing" / f"pages-{tag}.jsonl"
    _, *events, footer = map(json.loads, path.read_text().splitlines())
    if footer != {"failed": 0, "unchanged": True}:
        raise ValueError("missing reference")
    inputs = []
    for (name, ref, sha), event in zip(controls(large), events, strict=True):
        if name != event["graph"] or event["image_hash"] != ref["image_sha256"]:
            raise ValueError("inconsistent baseline")
        inputs.append((name, event, sha))
    return digest(path), inputs


def modes(large):
    return ["scatter", "blocks"] if large else ["cycle", "scatter", "blocks"]


def failed(data):
    return "error" in data or data["process_peak_bytes"] > MAX_RAM


def trial(args, name, ref, sha):
    record = dict(graph=name)
    build = ref["build"]
    if sha is None:
        source = [name, str(build["rows"])]
    else:
        rows = (
            args.rows if args.large else args.sources / f"l4-pilot-{name}" / "rows.bin"
        )
        if digest(rows) != sha:
            return record | dict(error="changed input")
        source = ["file", rows]
    reserve = (args.reserve_gib << 30) + (0 if args.large else ref["overlap"])
    if shutil.disk_usage(args.out.parent).free < reserve:
        return record | dict(error="insufficient disk")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        image = args.image if args.large else Path(tmp) / "image"
        if not args.large:
            runs = Path(tmp) / "runs"
            prep = attempt(args.exe, "pages", [*source, str(CAP), runs, image])
            for k in ("build_ns", "write_ns"):
                prep.pop(k, None)
            record["preparation"] = prep
            if failed(prep) or digest(runs) != ref["run_hash"]:
                return record | dict(error="preparation")
            runs.unlink()
        record["image_hash"] = digest(image)
        if record["image_hash"] != ref["image_hash"]:
            return record | dict(error="wrong image")
        for mode in modes(args.large):
            event = attempt(
                args.exe, f"{mode}-spo", [*source, str(CAP), "unused", image]
            )
            record[mode] = event
            if failed(event):
                record.setdefault("error", mode)
            if digest(image) != record["image_hash"]:
                return record | dict(error="image changed")
    return record


def campaign(args, control, inputs):
    meta = dict(
        schema="grammar-scan-1",
        control=control,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE.parent, text=True
        ).strip(),
        executable=digest(args.exe),
        harness=digest(HERE),
        block=SLOT,
        budget=BUDGET,
        compiler='rustc +1.100.0 --edition=2021 -O -D warnings --cfg feature="footprint"',
        modes=modes(args.large),
        platform=platform.system(),
        machine=platform.machine(),
        conditions="one local worker, fresh process per mode, shared host, no timing, independent cold eight-way LRU models",
    )
    with args.out.open("x") as stream:

        def save(event):
            print(json.dumps(event, separators=(",", ":")), file=stream, flush=True)

        save(meta)
        failures = 0
        for item in inputs:
            event = trial(args, *item)
            save(event)
            failures += int("error" in event)
            print(event["graph"], event.get("error", "ok"), flush=True)
        save(dict(failed=failures, unchanged=digest(args.exe) == meta["executable"]))


def locality(event, ref, key, length, accesses=None):
    count = event[key + "_refs"]
    total = event[key + "_lines"]
    small = event[key + "_32k"]
    large = event[key + "_2m"]
    if total != ceil(length, 64) or not 0 <= large <= small <= count:
        raise ValueError("invalid line count")
    if key == "image":
        reads = event["read_bytes"] // 8
        if length != ref["image"] or not reads <= count <= 2 * reads:
            raise ValueError("invalid image counters")
    elif (
        count != accesses
        or large < total
        or (total <= 32768 and large != total)
        or (total <= 512 and small != total)
    ):
        raise ValueError("invalid scratch counters")


def check_method(ref, event, mode):
    b = ref["build"]
    c, d, n, s = b["tokens"], b["labels"], b["rows"], b["subjects"]
    if (
        failed(event)
        or event["verified"] != 1
        or event["distinct"] != n
        or event["read_bytes"] % 8
        or event["first_bytes"] > event["read_bytes"]
    ):
        raise ValueError("missing SPO comparison")
    locality(event, ref, "image", ref["image"])
    if mode == "cycle":
        for key in ("slots", "heads", "links"):
            locality(event, ref, key, 0, 0)
        return
    blocked = mode == "blocks"
    r = ceil(c, SLOT) if blocked else 0
    slots = min(c, SLOT) if blocked else c
    queue = d if blocked else 0
    moves = event["scheduled"]
    locality(event, ref, "slots", 4 * slots, 2 * c)
    locality(event, ref, "heads", 4 * r, moves + r)
    locality(event, ref, "links", 8 * queue, 2 * moves)
    coarse = min(n - c, d)
    preflight = 4 * s if 4 * s < 16 * coarse and 4 * s <= BUDGET else 0
    bound = event["peak"] if preflight else coarse
    scratch = max(preflight, 4 * slots + 4 * r + 8 * queue + 16 * bound)
    if (
        event["blocks"] != int(blocked)
        or event["complete"] != 1
        or event["placed"] != c
        or event["preflight"] != preflight
        or event["peak"] > coarse
        or event["bound"] != bound
        or event["reserved"] != scratch
        or scratch > BUDGET
        or not queue <= moves <= (c if blocked else 0)
    ):
        raise ValueError("invalid sweep workspace")
    bits = (c - 1).bit_length() + d.bit_length()
    stored = bits + 12 <= 64
    if (
        event["slot_reloads"] != (0 if stored else moves)
        or not 0 <= event["end_reloads"] <= moves
        or (bits + 12 * int(stored) == 64 and event["end_reloads"] != moves)
    ):
        raise ValueError("invalid cursor reloads")


def verify(args, control, inputs):
    meta, *events, footer = map(json.loads, args.out.read_text().splitlines())
    if (
        meta["schema"] != "grammar-scan-1"
        or meta["control"] != control
        or meta["block"] != SLOT
        or meta["budget"] != BUDGET
        or meta["modes"] != modes(args.large)
        or footer != {"failed": 0, "unchanged": True}
    ):
        raise ValueError("incomplete scan campaign")
    for (name, ref, _), event in zip(inputs, events, strict=True):
        if name != event["graph"] or event["image_hash"] != ref["image_hash"]:
            raise ValueError("control mismatch")
        if not args.large and (
            failed(event["preparation"])
            or event["preparation"]["spill"] != ref["scratch"]
        ):
            raise ValueError("missing preparation")
        for mode in modes(args.large):
            check_method(ref, event[mode], mode)
        a, b = event["blocks"], event["scatter"]
        if (
            a["peak"] != b["peak"]
            or a["buffered"] != b["buffered"] + a["scheduled"]
            or a["sorted"] != b["sorted"] + a["scheduled"]
            or a["read_bytes"] < b["read_bytes"]
            or (
                not a["slot_reloads"]
                and not a["end_reloads"]
                and a["read_bytes"] != b["read_bytes"]
            )
        ):
            raise ValueError("unexplained differences between routes")
    print(
        len(events), "images", len(events) * len(meta["modes"]), "exact SPO comparisons"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--exe", type=Path)
    p.add_argument("--sources", type=Path)
    p.add_argument("--large", action="store_true")
    p.add_argument("--rows", type=Path)
    p.add_argument("--image", type=Path)
    p.add_argument("--reserve-gib", type=int, default=0)
    args = p.parse_args()
    if args.reserve_gib < 0:
        p.error("negative reserve")
    control, items = prior(args.large)
    if args.exe:
        if not ((args.rows and args.image) if args.large else args.sources):
            p.error("missing inputs")
        campaign(args, control, items)
    verify(args, control, items)


if __name__ == "__main__":
    main()
