#!/usr/bin/env python3
"""Compare startup proofs on three extreme geometries and one pinned image."""

import argparse
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile

from spo import CAP, attempt, ceil, digest, failed, prior

MODES = ("original", "heads", "ready")
N = 8192


def rows(name):
    if name == "single":
        yield from ((s, 0, s) for s in range(N))
        return
    yield from ((0, 0, o) for o in range(N))
    if name == "gap":
        yield (1, 1, 0)
        yield from ((2, 0, o) for o in range(N))


def cases(large):
    if large:
        _, inputs = prior(True)
        name, ref, _ = inputs[0]
        b = ref["build"]
        return {
            name: (b["rows"], b["heads"], b["tokens"], b["labels"], ref["image_hash"])
        }
    return dict(
        wide=(N, 1, N, N, None),
        gap=(2 * N + 1, 3, 2 * N + 1, N + 1, None),
        single=(N, N, N, N, None),
    )


def trial(args, name, expected):
    row = dict(graph=name)
    if shutil.disk_usage(args.out.parent).free < (args.reserve_gib << 30) + (
        0 if args.large else 4 << 20
    ):
        return row | dict(error="insufficient disk")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        image = args.image
        if not args.large:
            image = Path(tmp) / "image"
            source = Path(tmp) / "raw"
            with source.open("xb") as stream:
                for triple in rows(name):
                    stream.write(struct.pack("<QQQ", *triple))
            create = attempt(
                args.exe, "pages", ["file", source, str(CAP), Path(tmp) / "runs", image]
            )
            row["create"] = create
            if failed(create):
                return row | dict(error="fixture build")
            exact = attempt(
                args.exe, "verify-spo", ["file", source, str(CAP), "unused", image]
            )
            row["exact"] = exact
            if failed(exact):
                return row | dict(error="fixture read")
        row.update(image_hash=digest(image), image=image.stat().st_size)
        if expected and row["image_hash"] != expected:
            return row | dict(error="changed image")
        for method in MODES:
            stage = attempt(args.exe, "open-" + method, [image])
            row[method] = stage
            if failed(stage):
                row.setdefault("error", method)
            if digest(image) != row["image_hash"]:
                return row | dict(error="image changed")
    return row


def campaign(args, inputs):
    meta = dict(
        schema="grammar-open-1",
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
        modes=MODES,
        executable=digest(args.exe),
        harness=digest(Path(__file__)),
        compiler='rustc +1.100.0 --edition=2021 -O -D warnings --cfg feature="footprint"',
        platform=platform.system(),
        machine=platform.machine(),
        conditions="one fresh process per method on shared host, arbitrary OS cache, diagnostic elapsed ns read after image bytes in RAM",
    )
    with args.out.open("x") as stream:

        def save(event):
            print(json.dumps(event, separators=(",", ":")), file=stream, flush=True)

        save(meta)
        errors = 0
        for name, control in inputs.items():
            e = trial(args, name, control[-1])
            save(e)
            errors += int("error" in e)
            print(name, e.get("error", "ok"), flush=True)
        save(dict(failed=errors, unchanged=meta["executable"] == digest(args.exe)))


def verify(args, inputs):
    meta, *events, footer = map(json.loads, args.out.read_text().splitlines())
    if (
        meta["schema"] != "grammar-open-1"
        or tuple(meta["modes"]) != MODES
        or footer != {"failed": 0, "unchanged": True}
    ):
        raise ValueError("incomplete proof campaign")
    for (name, (n, h, c, d, sha)), e in zip(inputs.items(), events, strict=True):
        if name != e["graph"] or (sha and e["image_hash"] != sha):
            raise ValueError("image mismatch")
        if not sha and (
            failed(e["create"]) or failed(e["exact"]) or e["exact"]["distinct"] != n
        ):
            raise ValueError("incomplete control")
        widths = (
            16 * h,
            4 * h if h < c else 0,
            (20 if d < c else 8) * ceil(c, 64) if h < c else 0,
        )
        original = e["original"]
        for i, method in enumerate(MODES):
            record = e[method]
            if (
                failed(record)
                or record["choice"] != i
                or record["workspace"] != widths[i]
                or (record["rows"], record["heads"], record["tokens"], record["labels"])
                != (n, h, c, d)
                or record["decode_bytes"] != original["decode_bytes"]
                or record["check_bytes"] - record["incidence_bytes"]
                != original["check_bytes"] - original["incidence_bytes"]
                or not 0 <= record["incidence_bytes"] <= record["check_bytes"]
            ):
                raise ValueError("inconsistent geometry or work")
        repeated = e["heads"]["probes"]
        if (
            original["probes"] != c
            or e["ready"]["probes"] != repeated
            or not c - d + int(c > d) <= repeated <= min(c, 2 * (c - d))
        ):
            raise ValueError("wrong repeated-label probes")
    print(
        len(events),
        "identical accepted images",
        len(events) * len(MODES),
        "independent openings",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--exe", type=Path)
    p.add_argument("--large", action="store_true")
    p.add_argument("--image", type=Path)
    p.add_argument("--reserve-gib", type=int, default=0)
    args = p.parse_args()
    if args.reserve_gib < 0:
        p.error("negative reserve")
    inputs = cases(args.large)
    if args.exe:
        if args.large and not args.image:
            p.error("missing image")
        campaign(args, inputs)
    verify(args, inputs)


if __name__ == "__main__":
    main()
