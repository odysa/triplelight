#!/usr/bin/env python3
"""Charge synthetic POS preparation separately, check migration and readback."""

import argparse
import gzip
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from witness import attempt, digest
from ingest import summary

ROOT = Path(__file__).resolve().parents[2] / "results"
PANEL = ROOT / "ingest" / "ingest-1m.gz"
LARGE = ROOT / "spans" / "routing" / "large.jsonl"
CAP = 65536


def controls(large):
    if large:
        meta, event, _, footer = map(json.loads, LARGE.read_text().splitlines())
        if footer["failed"] or event["route"] != "carry":
            raise ValueError("missing reference")
        base = event["construction"]
        if base["image"] != meta["source"]["image"]:
            raise ValueError("different archived builds")
        yield (
            "adaptive",
            base | dict(image_sha256=base["image"]),
            meta["source"]["input"],
        )
        return
    with gzip.open(PANEL, "rb") as stream:
        meta = json.loads(stream.readline())
    cases = summary(PANEL)["cases"]
    for name in meta["graphs"]:
        ref = meta["sources"].get(name, {}).get("dump_sha256")
        yield name, cases[name]["carry"], ref


def trial(args, name, base, sha):
    n = base["rows"]
    if sha is not None:
        path = (
            args.rows if args.large else args.sources / f"l4-pilot-{name}" / "rows.bin"
        )
        if digest(path) != sha:
            raise ValueError("different input")
        source = ["file", path]
    else:
        source = [name, str(n)]
    result = dict(graph=name)
    reserve = (args.reserve_gib << 30) + 24 * n + base["bytes"]
    if shutil.disk_usage(args.out.parent).free < reserve:
        return result | dict(error="insufficient disk")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
        pos, image = Path(directory) / "pos", Path(directory) / "image"
        phases = [
            ("prepare", "unused", pos),
            ("native", pos, image),
            ("verify-spo" if args.large else "verify", "unused", image),
        ]
        for mode, extra, path in phases:
            e = attempt(args.exe, mode, [*source, str(CAP), extra, path])
            for key in ("build_ns", "write_ns"):
                e.pop(key, None)
            result[mode] = e
            if "error" in e:
                return result | dict(error=mode)
            if e["process_peak_bytes"] > 2 << 30:
                return result | dict(error="stage exceeded budget")
            if mode in ("prepare", "native"):
                e.update(sha256=digest(path), size=path.stat().st_size)
    return result


def campaign(args, refs):
    metadata = dict(
        schema="interval-migration-1",
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        control=digest(LARGE if args.large else PANEL),
        compiler="rustc +1.100.0 --edition=2021 -O -D warnings",
        executable=digest(args.exe),
        harness=digest(Path(__file__)),
        platform=platform.system(),
        machine=platform.machine(),
        cap=CAP,
        conditions="one worker, shared CPU and caches, separate POS sort and source, no timings",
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


def verify(args, refs):
    with args.out.open() as stream:
        meta, *events, footer = map(json.loads, stream)
    if (
        meta["schema"] != "interval-migration-1"
        or meta["cap"] != CAP
        or meta["control"] != digest(LARGE if args.large else PANEL)
        or footer != {"failed": 0, "unchanged": True}
    ):
        raise ValueError("incomplete migration")
    scans = "verify-spo" if args.large else "verify"
    for (name, base, _), e in zip(refs, events, strict=True):
        pos, run, readback = e["prepare"], e["native"], e[scans]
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
            or any(run[k] != base[k] for k in keys)
            or run["sha256"] != base["image_sha256"]
            or run["size"] != run["bytes"]
            or run["runs"]
            or run["spill"]
            or run["patches"]
            or run["extensions"]
            or run["pos_source"] != run["source"]
            or run["rows"] != run["source"]
            or run["label_mask_bytes"] != 8 * ((run["tokens"] + 63) // 64)
            or pos["sorted_rows"] != run["pos_source"]
            or pos["ordered_bytes"] != 24 * run["source"]
            or pos["size"] != pos["ordered_bytes"]
            or readback["distinct"] != run["rows"]
            or readback["verified"] != (1 if args.large else 6)
            or any(t["process_peak_bytes"] > 2 << 30 for t in (pos, run, readback))
        ):
            raise ValueError("migration, prep, memory, digest or source mismatch")
    print(
        len(events),
        "identical images",
        sum(e[scans]["verified"] for e in events),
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
            p.error("provide the hashed inputs")
        campaign(args, refs)
    verify(args, refs)


if __name__ == "__main__":
    main()
