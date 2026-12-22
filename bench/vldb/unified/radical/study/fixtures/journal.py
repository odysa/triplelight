#!/usr/bin/env python3
"""Compare raw-SPO ordinal logs to the archived sorted-token builder."""

import argparse
import json
from math import gcd
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from migration import CAP, LARGE, PANEL, controls
from witness import attempt, digest

LIMIT = 2_000_000


def trial(args, name, base, sha):
    n = base["rows"]
    if sha is None:
        source = [name, str(n)]
    else:
        path = (
            args.rows if args.large else args.sources / f"l4-pilot-{name}" / "rows.bin"
        )
        if digest(path) != sha:
            raise ValueError("changed source")
        source = ["file", path]
    result = dict(graph=name)
    reserve = (args.reserve_gib << 30) + 4 * base["tokens"] + base["bytes"]
    if shutil.disk_usage(args.out.parent).free < reserve:
        return result | dict(error="insufficient disk")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
        log = Path(directory) / "log"
        image = Path(directory) / "image"
        run = attempt(args.exe, "journal", [*source, str(CAP), log, image, str(LIMIT)])
        for key in ("build_ns", "write_ns"):
            run.pop(key, None)
        result.update(build=run)
        if "error" in run:
            return result | dict(error="build")
        if run["process_peak_bytes"] > 2 << 30:
            return result | dict(error="memory")
        result.update(
            log_hash=digest(log),
            image_hash=digest(image),
            log=log.stat().st_size,
            image=image.stat().st_size,
            overlap=log.stat().st_size + image.stat().st_size,
        )
        log.unlink()
        check = "verify-spo" if args.large else "verify"
        read = attempt(args.exe, check, [*source, str(CAP), "unused", image])
        result.update(read=read)
        if "error" in read:
            result["error"] = "verification"
    return result


def campaign(args, refs):
    metadata = dict(
        schema="grammar-log-1",
        control=digest(LARGE if args.large else PANEL),
        cap=CAP,
        limit=LIMIT,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
        executable=digest(args.exe),
        harness=digest(Path(__file__)),
        platform=platform.system(),
        machine=platform.machine(),
        compiler='rustc +1.100.0 --edition=2021 -O -D warnings --cfg feature="footprint"',
        conditions="one worker, shared CPU and caches, no timings, independent 8-way LRU models on aligned replay arrays",
    )
    with args.out.open("x") as stream:

        def save(e):
            print(json.dumps(e, separators=(",", ":")), file=stream, flush=True)

        save(metadata)
        failed = 0
        for fields in refs:
            result = trial(args, *fields)
            failed += int("error" in result)
            save(result)
            print(result["graph"], result.get("error", "ok"), flush=True)
        save(dict(failed=failed, unchanged=metadata["executable"] == digest(args.exe)))


def check_lines(run):
    c, d = run["tokens"], run["labels"]
    w = (c - 1).bit_length()
    words = c + (c * w - 1) // 64 - (c - 1) // (64 // gcd(w, 64)) if w else 0
    for key, count, lines in (
        ("slot", words, (c * w + 511) // 512),
        ("cursor", c, (d + 7) // 8),
    ):
        if (
            run[f"{key}_words"] != count
            or run[f"{key}_lines"] != lines
            or not lines <= run[f"{key}_2m"] <= run[f"{key}_32k"] <= count
        ):
            raise ValueError("inconsistent replay traffic")
        for capacity, metric in ((512, "32k"), (32768, "2m")):
            if lines <= capacity and run[f"{key}_{metric}"] != lines:
                raise ValueError("unexpected eviction in a fitting array")


def verify(args, refs):
    with args.out.open() as stream:
        meta, *events, footer = map(json.loads, stream)
    if (
        meta["schema"] != "grammar-log-1"
        or meta["control"] != digest(LARGE if args.large else PANEL)
        or meta["limit"] != LIMIT
        or meta["cap"] != CAP
        or footer != {"failed": 0, "unchanged": True}
    ):
        raise ValueError("incomplete journal campaign")
    for (name, base, _), e in zip(refs, events, strict=True):
        run, read = e["build"], e["read"]
        keys = (
            "rows",
            "bytes",
            "payload",
            "navigation",
            "replicas",
            "framing",
            "subjects",
            "giants",
            "tokens",
            "heads",
            "labels",
            "predicates",
        )
        if (
            name != e["graph"]
            or e["image_hash"] != base["image_sha256"]
            or e["image"] != base["bytes"]
            or any(run[k] != base[k] for k in keys)
            or run["source"] != run["rows"]
            or run["labels"] > LIMIT
            or run["runs"]
            or run["extensions"]
            or run["patches"]
            or run["spill"] != e["log"]
            or 4 * run["tokens"] != e["log"]
            or base["spill"] != 6 * e["log"]
            or e["overlap"] != e["log"] + e["image"]
            or read["verified"] != (1 if args.large else 6)
            or read["distinct"] != run["rows"]
            or max(run["process_peak_bytes"], read["process_peak_bytes"]) > 2 << 30
        ):
            raise ValueError("journal control mismatch")
        check_lines(run)
    print(
        len(events),
        "identical images",
        sum(e["read"]["verified"] for e in events),
        "ordered scans",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--exe", type=Path)
    p.add_argument("--sources", type=Path)
    p.add_argument("--rows", type=Path)
    p.add_argument("--large", action="store_true")
    p.add_argument("--reserve-gib", type=int, default=0)
    args = p.parse_args()
    if args.reserve_gib < 0:
        p.error("reserve must be nonnegative")
    refs = list(controls(args.large))
    if args.exe:
        if not (args.rows if args.large else args.sources):
            p.error("provide the input sources")
        campaign(args, refs)
    verify(args, refs)


if __name__ == "__main__":
    main()
