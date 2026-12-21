#!/usr/bin/env python3
"""One worker, fresh input iterator and scratch file, then separate strict readback."""

from collections import defaultdict
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from ledger import digest, REAL, schedule

GRAPHS = ("identical", "cluster", "stripe", "shift", "unique", "wide")
LARGE = ("cluster", "shift", "unique", "wide")
MIB = 1 << 20


def fingerprint(path):
    h = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(MIB):
            h.update(chunk)
    return h.hexdigest()


def gate(args):
    if not args.large:
        return
    if not args.prerequisite or args.sources:
        raise ValueError("supply the successful 1M study only")
    study = summary(args.prerequisite)
    with gzip.open(args.prerequisite, "rb") as raw:
        manifest = json.loads(raw.readline())
    if (manifest["rows"] != 1_000_000 or manifest["executable"] != digest(args.exe)
            or not set(LARGE) <= set(study["cases"])):
        raise ValueError("incompatible prerequisite study")


def parse(text):
    return {k: int(v) for k, v in (token.split("=", 1) for token in text.split())}


def measure(command, structural):
    if not structural and platform.system() in ("Darwin", "Linux"):
        command = ["/usr/bin/time", "-lp" if platform.system() == "Darwin" else "-v", *command]
    proc = subprocess.run(command, capture_output=True, timeout=600, text=True)
    if proc.returncode:
        raise RuntimeError(f"exit {proc.returncode} {proc.stderr[:1300]}")
    data = parse(proc.stdout)
    if structural:
        data.pop("build_ns")
        data.pop("write_ns")
    elif platform.system() == "Darwin":
        data["peak_bytes"] = int(re.search(r"(\d+)\s+maximum resident set size", proc.stderr)[1])
        data["cpu_s"] = sum(float(v) for v in re.findall(r"(?m)^(?:user|sys) ([\d.]+)", proc.stderr))
    elif platform.system() == "Linux":
        data["peak_bytes"] = 1024 * int(re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", proc.stderr)[1])
        data["cpu_s"] = sum(float(v) for v in re.findall(r"(?:User|System) time \(seconds\): ([\d.]+)", proc.stderr))
    return data


def trial(args, manifest, graph, turn, variant):
    record = dict(key=[graph, turn, variant])
    structural = graph in REAL
    n = manifest["sources"][graph]["rows"] if structural else manifest["rows"]
    block = manifest["block"]
    with TemporaryDirectory(dir=args.out.parent, prefix="batch-") as temp:
        spill, image = Path(temp) / "sorted", Path(temp) / "index"
        source = ["file", args.sources / f"l4-pilot-{graph}" / "rows.bin"] if structural else [graph, str(n)]
        rest = [*source, str(block), spill, image]
        try:
            information = measure([args.exe, variant, *rest], structural)
            record["info"] = information
            sizes = [p.stat() for p in [spill, image] if p.exists()]
            disk = sum(x.st_size for x in sizes)
            information["reserved_disk"] = sum(x.st_blocks * 512 for x in sizes)
            information["image_sha256"] = fingerprint(image)
            if (information["rows"] != n or image.stat().st_size != information["bytes"]
                    or disk != information["bytes"] + information.get("spill", 0)):
                raise ValueError("row or spill accounting mismatch")
            if disk > 850 * MIB or information["reserved_disk"] > 850 * MIB:
                raise ValueError("scratch cap exceeded")
            if variant != "whole":
                if (information["spill"] != 24 * information["tokens"]
                        or information["runs"] != (information["tokens"] + block - 1) // block):
                    raise ValueError("token ordering accounting mismatch")
            verify = subprocess.run([args.exe, "verify", *rest], text=True,
                                    capture_output=True, timeout=900)
            if verify.returncode or parse(verify.stdout) != {"verified": 6, "distinct": n}:
                raise ValueError(f"readback failure {verify.stderr[:1300]}")
            record["verified"] = 6
        except Exception as exc:
            record["error"] = re.sub(r"/[^\s,']+", "<path>", str(exc))[:1500]
    return record


def campaign(args):
    gate(args)
    sources = {}
    if args.sources:
        for name in REAL:
            folder = args.sources / f"l4-pilot-{name}"
            native = json.loads((folder / "native.json").read_bytes())
            if fingerprint(folder / "rows.bin") != native["dump_sha256"]:
                raise ValueError("changed structural source")
            sources[name] = native
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                       cwd=Path(__file__).parent).strip()
    manifest = dict(schema="carry-1", graphs=LARGE if args.large else [*GRAPHS, *sources],
                    sources=sources, layouts=["carry"] if args.large else ["whole", "cut", "carry"],
                    rows=10_000_000 if args.large else 1_000_000, turns=1 if args.large else 2,
                    block=65536, executable=digest(args.exe), revision=revision, driver=digest(Path(__file__)),
                    compiler="rustc 1.100.0 --edition=2021 -O -D warnings",
                    prerequisite=digest(args.prerequisite) if args.prerequisite else None,
                    os=platform.system(), release=platform.release(), machine=platform.machine(),
                    conditions="one local process at a time, shared host, no cache control")
    failures = 0
    with args.out.open("xb") as raw, gzip.GzipFile(
            filename="", fileobj=raw, mode="wb", mtime=0) as records:
        def save(record):
            records.write(json.dumps(record, separators=(",", ":")).encode() + b"\n")
            records.flush()
        save(manifest)
        for cell in schedule(manifest):
            event = trial(args, manifest, *cell)
            save(event)
            failures += int("error" in event)
            print(*cell, event.get("error", "ok"), flush=True)
        save(dict(errors=failures, unchanged=digest(args.exe) == manifest["executable"]))
    return int(failures > 0)


def summary(path):
    with gzip.open(path, "rb") as raw:
        manifest, *events, footer = map(json.loads, raw)
    if (manifest["schema"] != "carry-1" or footer != {"errors": 0, "unchanged": True}
            or [tuple(e["key"]) for e in events] != list(schedule(manifest))
            or any(e.get("verified") != 6 or "error" in e for e in events)):
        raise ValueError("failed or incomplete campaign")
    cases = defaultdict(list)
    for event in events:
        graph, _, layout = event["key"]
        cases[graph, layout].append(event["info"])
    out = dict(sha256=digest(path), builds=len(events),
               scans=sum(e["verified"] for e in events), cases={})
    for (graph, layout), rows in cases.items():
        fields = {k: v for k, v in rows[0].items()
                  if k not in ("build_ns", "write_ns", "cpu_s", "peak_bytes", "reserved_disk")}
        if any(row[k] != v for row in rows for k, v in fields.items()):
            raise ValueError("encoding changed across starts")
        fields["reserved_disk"] = max(row["reserved_disk"] for row in rows)
        if graph not in REAL:
            for key in ("build_ns", "write_ns", "cpu_s"):
                if key in rows[0]:
                    fields[key] = median(r[key] for r in rows)
            if "peak_bytes" in rows[0]:
                fields["peak_bytes"] = max(r["peak_bytes"] for r in rows)
            elapsed = median(r["build_ns"] + r["write_ns"] for r in rows)
            fields["million_rows_per_sec"] = round(1000 * fields["rows"] / elapsed, 4)
        out["cases"].setdefault(graph, {})[layout] = fields
    for case in out["cases"].values():
        stitched = case["carry"]
        if "whole" in case:
            if stitched["tokens"] + stitched["extensions"] != case["cut"]["tokens"]:
                raise ValueError("run accounting mismatch")
            if not stitched["giants"] and stitched["image_sha256"] != case["whole"]["image_sha256"]:
                raise ValueError("noncanonical stitched image")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--large", action="store_true")
    parser.add_argument("--prerequisite", type=Path)
    args = parser.parse_args()
    if args.exe:
        return campaign(args)
    print(json.dumps(summary(args.out), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
