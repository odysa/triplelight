#!/usr/bin/env python3
"""Independently decode every scratch page and verify the persisted image."""

import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from migration import CAP, LARGE, PANEL, controls
from witness import attempt, digest

RUN = 1 << 19
PAGE = 128
MAX_RAM = 2 << 30


def ceil(n, d):
    return (n + d - 1) // d


def run_bound(n):
    """Upper bound from disjoint maxima in a sorted 128-bit interval."""
    p = ceil(n, PAGE)
    if n == RUN:
        return (p * (136 + PAGE * 19 + (PAGE - 1) * 117 + 7) - 127) // 8
    return 16 * n + p + ceil(n * (n - 1).bit_length(), 8)


def exact(src, size):
    payload = src.read(size)
    if len(payload) != size:
        raise ValueError("incomplete scratch page")
    return int.from_bytes(payload, "little")


def audit(path, tokens):
    """Decode without using the Rust reader, counts or offsets."""
    histogram = Counter()
    spans = []
    delta_bits = ordinal_bits = padding = 0
    with path.open("rb") as src:
        for start in range(0, tokens, RUN):
            n = min(RUN, tokens - start)
            before = src.tell()
            bits = (n - 1).bit_length()
            ordinal_bits += bits * n
            seen = bytearray(n)
            previous = None
            for i in range(0, n, PAGE):
                k = min(PAGE, n - i)
                key = exact(src, 16)
                width = exact(src, 1)
                if width > 128:
                    raise ValueError("oversized label gap")
                histogram[width] += 1
                delta_bits += (k - 1) * width
                size = bits * k + (k - 1) * width
                padding += (-size) % 8
                fields = exact(src, ceil(size, 8))
                largest = 0
                for j in range(k):
                    if j:
                        gap = fields & ((1 << width) - 1)
                        fields >>= width
                        largest = max(largest, gap)
                        key += gap
                    local = fields & ((1 << bits) - 1)
                    fields >>= bits
                    if key >= 1 << 128 or local >= n or seen[local]:
                        raise ValueError("invalid ordinal or key")
                    if previous is not None and previous >= (key, local):
                        raise ValueError("incorrect run order")
                    previous = key, local
                    seen[local] = 1
                if fields or largest.bit_length() != width:
                    raise ValueError("noncanonical padding or width")
            if not all(seen):
                raise ValueError("missing ordinal")
            spans.append(src.tell() - before)
        if src.read(1):
            raise ValueError("trailing scratch data")
    return dict(
        histogram=dict(sorted(histogram.items())),
        spans=spans,
        delta_bits=delta_bits,
        ordinal_bits=ordinal_bits,
        padding=padding,
    )


def trial(args, name, ref, sha):
    record = dict(graph=name)
    if sha is None:
        source = [name, str(ref["rows"])]
    else:
        path = (
            args.rows if args.large else args.sources / f"l4-pilot-{name}" / "rows.bin"
        )
        if digest(path) != sha:
            raise ValueError("input changed")
        source = ["file", path]
    reserve = (args.reserve_gib << 30) + 20 * ref["tokens"] + ref["bytes"]
    if shutil.disk_usage(args.out.parent).free < reserve:
        return record | dict(error="insufficient disk")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as folder:
        runs, image = Path(folder) / "runs", Path(folder) / "image"
        cmd = [*source, str(CAP), runs, image]
        build = attempt(args.exe, "pages", cmd)
        for field in ("write_ns", "build_ns"):
            build.pop(field, None)
        record["build"] = build
        if "error" in build or build["process_peak_bytes"] > MAX_RAM:
            return record | dict(error="build")
        record.update(
            scratch=runs.stat().st_size,
            image=image.stat().st_size,
            overlap=runs.stat().st_size + image.stat().st_size,
            run_hash=digest(runs),
            image_hash=digest(image),
        )
        try:
            record["audit"] = audit(runs, ref["tokens"])
        except ValueError as e:
            return record | dict(error=str(e))
        runs.unlink()
        mode = "verify-spo" if args.large else "verify"
        read = attempt(args.exe, mode, [*source, str(CAP), "unused", image])
        record["read"] = read
        if "error" in read or read["process_peak_bytes"] > MAX_RAM:
            return record | dict(error="verification")
    return record


def campaign(args, inputs):
    metadata = dict(
        schema="grammar-pages-1",
        control=digest(LARGE if args.large else PANEL),
        cap=CAP,
        run=RUN,
        page=PAGE,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
        executable=digest(args.exe),
        harness=digest(Path(__file__)),
        platform=platform.system(),
        machine=platform.machine(),
        compiler='rustc +1.100.0 --edition=2021 -O -D warnings --cfg feature="footprint"',
        conditions="one worker, shared host, no timings, independent 8-way LRU models on aligned translation arrays",
    )
    with args.out.open("x") as stream:

        def save(e):
            print(json.dumps(e, separators=(",", ":")), file=stream, flush=True)

        save(metadata)
        failed = 0
        for fields in inputs:
            event = trial(args, *fields)
            failed += int("error" in event)
            save(event)
            print(event["graph"], event.get("error", "ok"), flush=True)
        save(dict(failed=failed, unchanged=digest(args.exe) == metadata["executable"]))


def check_pages(build, observed):
    c = build["tokens"]
    runs, pages = ceil(c, RUN), ceil(c, PAGE)
    spans = observed["spans"]
    window = min(64 << 10, (32 << 20) // max(1, runs))
    sizes = [min(RUN, c - start) for start in range(0, c, RUN)]
    hist = {int(w): n for w, n in observed["histogram"].items()}
    header = 17 * pages
    ordinals = sum(n * (n - 1).bit_length() for n in sizes)
    max_gaps = sum((PAGE - 1) * w * n for w, n in hist.items())
    missing = (-c) % PAGE
    gaps = observed["delta_bits"]
    if (
        len(spans) != runs
        or build["runs"] != runs
        or pages != build["pages"]
        or sum(hist.values()) != pages
        or any(w < 0 or w > 128 or n < 1 for w, n in hist.items())
        or build["spill"] != sum(spans)
        or any(length > run_bound(n) for length, n in zip(spans, sizes, strict=True))
        or build["windows"] != sum(min(window, b) for b in spans)
        or build["refills"] != sum(ceil(b, window) for b in spans)
        or build["decoded"] != 24 * sum(min(PAGE, n) for n in sizes)
        or observed["ordinal_bits"] != ordinals
        or max_gaps - gaps not in ({w * missing for w in hist} or {0})
        or not 0 <= observed["padding"] <= 7 * pages
        or 8 * (build["spill"] - header) != ordinals + gaps + observed["padding"]
    ):
        raise ValueError("inconsistent page receipt")


def check_map(b):
    c, sections, blocks = b["tokens"], b["sections"], b["blocks"]
    mixed, shifts, indirect = b["mixed"], b["shifts"], b["indirect"]
    if (
        sections > b["heads"]
        or (sections == 0) != (c == 0)
        or blocks != (ceil(c, 32) if sections > 1 else 0)
        or not 0 <= mixed <= blocks
        or not 2 * mixed <= shifts <= min(indirect, mixed + max(0, sections - 1))
        or not 32 * mixed - ((-c) % 32) <= indirect <= min(32 * mixed, c)
        or b["label_mask_bytes"] != 8 * ceil(c, 64)
    ):
        raise ValueError("inconsistent translation receipt")
    for k, refs, lines in (
        ("block", c if blocks else 0, ceil(blocks, 8)),
        ("shift", indirect, ceil(shifts, 16)),
    ):
        small, large = b[k + "_32k"], b[k + "_2m"]
        if (
            refs != b[k + "_words"]
            or lines != b[k + "_lines"]
            or not lines <= large <= small <= refs
            or lines <= 512
            and small != lines
            or lines <= 32768
            and large != lines
        ):
            raise ValueError("inconsistent translation locality")


def verify(args, inputs):
    meta, *events, footer = map(json.loads, args.out.read_text().splitlines())
    if (
        meta["schema"] != "grammar-pages-1"
        or meta["control"] != digest(LARGE if args.large else PANEL)
        or [meta[k] for k in ("cap", "run", "page")] != [CAP, RUN, PAGE]
        or footer != {"failed": 0, "unchanged": True}
    ):
        raise ValueError("incomplete campaign")
    for (name, ref, _), e in zip(inputs, events, strict=True):
        b, read = e["build"], e["read"]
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
            e["graph"] != name
            or e["image_hash"] != ref["image_sha256"]
            or e["image"] != ref["bytes"]
            or any(ref[k] != b[k] for k in keys)
            or b["source"] != ref["rows"]
            or b["extensions"]
            or b["patches"]
            or e["scratch"] != b["spill"]
            or e["overlap"] != e["scratch"] + e["image"]
            or read["verified"] != (1 if args.large else 6)
            or read["distinct"] != ref["rows"]
            or max(read["process_peak_bytes"], b["process_peak_bytes"]) > MAX_RAM
        ):
            raise ValueError("image or execution mismatch")
        check_pages(b, e["audit"])
        check_map(b)
    print(
        len(events),
        "identical images",
        sum(e["read"]["verified"] for e in events),
        "scans",
        sum(e["build"]["tokens"] for e in events),
        "scratch ordinals",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--exe", type=Path)
    p.add_argument("--large", action="store_true")
    p.add_argument("--sources", type=Path)
    p.add_argument("--rows", type=Path)
    p.add_argument("--reserve-gib", type=int, default=0)
    args = p.parse_args()
    if args.reserve_gib < 0:
        p.error("negative reserve")
    refs = list(controls(args.large))
    if args.exe:
        if not (args.rows if args.large else args.sources):
            p.error("missing input")
        campaign(args, refs)
    verify(args, refs)


if __name__ == "__main__":
    main()
