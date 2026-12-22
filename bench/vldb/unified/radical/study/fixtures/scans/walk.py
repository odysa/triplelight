#!/usr/bin/env python3
"""Check buffered startup, sample verification and exact SPO replay."""

import argparse
import json
from math import gcd
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile

from opening import cases, rows
from spo import CAP, attempt, ceil, digest, failed, prior

HERE = Path(__file__).resolve()
RESULTS = HERE.parents[3] / "results" / "spans" / "scans"
MODES = ("open", "stream", "walk", "replay")
FIXED = (
    "choice",
    "heads",
    "labels",
    "tokens",
    "rows",
    "workspace",
    "probes",
    "incidence_bytes",
    "check_bytes",
)


def access(i, width):
    return 8 * (1 + (width != 0) + ((i * width) % 64 + width > 64))


def entire(n, width):
    """Base reads, first data words and non-aligned interior word boundaries."""
    if not n or not width:
        return 8 * n
    boundaries = (n * width - 1) // 64
    aligned = (n - 1) // (64 // gcd(width, 64))
    return 8 * (2 * n + boundaries - aligned)


def inspect(image):
    """Read only headers and mark words. Derive exact walk work in isolation."""
    fields = []
    with image.open("rb") as f:
        if f.read(8) not in (b"TLRAD003", b"TLRAD006"):
            raise ValueError("expected ordinary reverse image")
        n = int.from_bytes(f.read(8), "little")
        for i in range(13):
            count, base, width = struct.unpack("<QQB", f.read(17))
            if width > 64:
                raise ValueError("invalid width")
            size = 8 * ceil(count * width, 64)
            fields.append((count, base, width, size))
            if i == 10:
                masks = f.read(size)
            else:
                f.seek(size, 1)
        if f.tell() != image.stat().st_size:
            raise ValueError("trailing or missing column")
    c, _, direct, _ = fields[6]
    words, base, marks, _ = fields[10]
    ranks = fields[11][2]
    samples, _, links, _ = fields[12]
    if words != ceil(c, 64) or fields[11][0] != words:
        raise ValueError("wrong bitmap or rank length")
    count = extra = 0
    for i in range(words):
        byte, bit = divmod(i * marks, 8)
        value = int.from_bytes(masks[byte : byte + 9], "little") >> bit
        mask = base + (value & ((1 << marks) - 1))
        if mask.bit_length() > min(64, c - 64 * i):
            raise ValueError("out of range mark")
        occurrences = mask.bit_count()
        count += occurrences
        extra += occurrences * (access(i, marks) + access(i, ranks))
    if count != samples:
        raise ValueError("mismatched link count")
    return dict(
        rows=n,
        slots=c,
        widths=[direct, marks, ranks, links],
        samples=samples,
        sample_bytes=sum(field[3] for field in fields[10:]),
        permutation=entire(c, direct),
        directory=entire(words, marks) + entire(words, ranks),
        lookup=extra,
        links=entire(count, links),
    )


def control(large):
    path = RESULTS / ("open-large.jsonl" if large else "open-panel.jsonl")
    _, *events, footer = map(json.loads, path.read_text().splitlines())
    if footer != {"failed": 0, "unchanged": True}:
        raise ValueError("incomplete opening control")
    checks = {e["graph"]: e for e in events}
    hashes = dict(opening=digest(path))
    if large:
        path = RESULTS / "large.jsonl"
        _, old, footer = map(json.loads, path.read_text().splitlines())
        if (
            footer != {"failed": 0, "unchanged": True}
            or checks[old["graph"]]["image_hash"] != old["image_hash"]
        ):
            raise ValueError("missing replay control")
        checks[old["graph"]]["replay"] = old["blocks"]
        hashes.update(scan=digest(path))
    return hashes, checks


def trial(args, name, ref):
    event = dict(graph=name)
    if shutil.disk_usage(args.out.parent).free < (args.reserve_gib << 30) + (
        0 if args.large else 4 << 20
    ):
        return event | dict(error="disk reserve")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        source, image = args.rows, args.image
        if args.large:
            _, items = prior(True)
            if digest(source) != items[0][2]:
                return event | dict(error="raw source mismatch")
        else:
            image = Path(tmp) / "image"
            source = Path(tmp) / "rows"
            with source.open("xb") as stream:
                for triple in rows(name):
                    stream.write(struct.pack("<QQQ", *triple))
            create = attempt(
                args.exe, "pages", ["file", source, str(CAP), Path(tmp) / "runs", image]
            )
            event["create"] = create
            if failed(create):
                return event | dict(error="fixture build")
        event.update(
            input_hash=digest(source),
            image_hash=digest(image),
            image=image.stat().st_size,
        )
        if event["image_hash"] != ref["image_hash"]:
            return event | dict(error="image mismatch")
        event["model"] = inspect(image)
        for method in MODES:
            if method == "replay":
                record = attempt(args.exe, "walk-blocks-spo", [source, image])
            else:
                record = attempt(args.exe, method + "-ready", [image])
            event[method] = record
            if failed(record):
                event.setdefault("error", method)
            if digest(image) != event["image_hash"]:
                return event | dict(error="image changed")
        if digest(source) != event["input_hash"]:
            return event | dict(error="input changed")
    return event


def campaign(args, hashes, checks):
    meta = dict(
        schema="grammar-walk-1",
        control=hashes,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE.parent, text=True
        ).strip(),
        modes=MODES,
        executable=digest(args.exe),
        harness=digest(HERE),
        compiler='rustc +1.100.0 --edition=2021 -O -D warnings --cfg feature="footprint"',
        platform=platform.system(),
        machine=platform.machine(),
        conditions="shared host, one worker, fresh process per arm and arbitrary caches, wall time diagnostics only",
    )
    with args.out.open("x") as stream:

        def save(event):
            print(json.dumps(event, separators=(",", ":")), file=stream, flush=True)

        save(meta)
        errors = 0
        for name, ref in checks.items():
            event = trial(args, name, ref)
            save(event)
            errors += int("error" in event)
            print(name, event.get("error", "ok"), flush=True)
        save(dict(failed=errors, unchanged=meta["executable"] == digest(args.exe)))


def verify(args, hashes, checks):
    meta, *events, footer = map(json.loads, args.out.read_text().splitlines())
    if (
        meta["schema"] != "grammar-walk-1"
        or tuple(meta["modes"]) != MODES
        or meta["control"] != hashes
        or footer != {"failed": 0, "unchanged": True}
        or tuple(checks) != tuple(cases(args.large))
    ):
        raise ValueError("incomplete campaign")
    for (name, ref), e in zip(checks.items(), events, strict=True):
        if (
            e["graph"] != name
            or e["image_hash"] != ref["image_hash"]
            or e["image"] != ref["image"]
        ):
            raise ValueError("control mismatch")
        if args.large:
            if e["input_hash"] != prior(True)[1][0][2]:
                raise ValueError("wrong raw input")
            if args.image and (
                digest(args.image) != e["image_hash"]
                or inspect(args.image) != e["model"]
            ):
                raise ValueError("supplied image differs")
        elif failed(e["create"]):
            raise ValueError("incomplete preparation")
        b, m = ref["ready"], e["model"]
        if m["slots"] != b["tokens"] or m["rows"] != b["rows"]:
            raise ValueError("unexpected image cardinalities")
        words = ceil(m["slots"], 64)
        decode = sum(m[k] for k in ("permutation", "directory", "lookup", "links"))
        peak = 16 * words + 8 * m["samples"] + m["sample_bytes"]
        if not m["permutation"] <= b["decode_bytes"] <= 2 * m["permutation"]:
            raise ValueError("unexpected direct accesses")
        for mode in MODES:
            r = e[mode]
            walk = mode in ("walk", "replay")
            if (
                failed(r)
                or r["input_bytes"] != e["image"]
                or r["window"] != (e["image"] if mode == "open" else 65536)
                or r["file_ns"] < r["open_ns"]
                or any(r[k] != b[k] for k in FIXED)
                or r["walk"] != int(walk)
                or r["samples"] != m["samples"]
                or r["sample_bytes"] != m["sample_bytes"]
                or r["cycle_workspace"] != (8 * words if walk else peak)
                or r["decode_bytes"] != (decode if walk else b["decode_bytes"])
            ):
                raise ValueError(f"opening evidence differs on {name} {mode}")
        replay = e["replay"]
        if (
            replay["verified"] != 1
            or replay["complete"] != 1
            or replay["blocks"] != 1
            or replay["distinct"] != m["rows"]
        ):
            raise ValueError("incomplete replay")
        if any(
            replay[k] != v
            for k, v in ref.get("replay", {}).items()
            if k != "process_peak_bytes"
        ):
            raise ValueError("changed scan counters")
    print(
        len(events),
        "images",
        len(events) * len(MODES),
        "checked openings and",
        len(events),
        "exact SPO comparisons",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--exe", type=Path)
    p.add_argument("--large", action="store_true")
    p.add_argument("--image", type=Path)
    p.add_argument("--rows", type=Path)
    p.add_argument("--reserve-gib", type=int, default=0)
    args = p.parse_args()
    if args.reserve_gib < 0:
        p.error("negative reserve")
    for w in range(65):
        for n in (0, 1, 63, 64, 65, 130, 1027):
            if entire(n, w) != sum(access(i, w) for i in range(n)):
                raise ValueError("word-crossing arithmetic")
    hashes, checks = control(args.large)
    if args.exe:
        if args.large and not (args.image and args.rows):
            p.error("large panel requires image and rows")
        campaign(args, hashes, checks)
    verify(args, hashes, checks)


if __name__ == "__main__":
    main()
