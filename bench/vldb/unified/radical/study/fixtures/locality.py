#!/usr/bin/env python3
"""Check streamed routing and cold packed-word footprints with no timings."""

import argparse
import json
from pathlib import Path
import platform
import subprocess
import tempfile
from witness import attempt, baseline, digest

CAP = 65536
ROUTES = ("carry", "grid")


def panel(path):
    manifest, records = baseline(path)
    return manifest, [r for r in records if r["layout"] == "period-runs-reverse"]


def run_large(args, route, temp):
    scratch = temp / "scratch"
    image = temp / "image"
    census = attempt(args.census, "spo", [args.rows, str(CAP)])
    if "error" in census:
        return census
    build = attempt(args.builder, route, ["file", args.rows, str(CAP), scratch, image])
    if "error" in build:
        return {"census": census, "error": build["error"]}
    for k in ("build_ns", "write_ns"):
        del build[k]
    build.update(
        scratch=scratch.stat().st_size, image=digest(image), length=image.stat().st_size
    )
    scratch.unlink()
    if build["process_peak_bytes"] > 2 << 30:
        return {
            "census": census,
            "construction": build,
            "error": "construction exceeded resident limit",
        }
    stats = attempt(args.exe, "image", ["file", args.rows, image])
    return dict(census=census, construction=build, **stats)


def campaign(args):
    binaries = dict(probe=digest(args.exe))
    if args.baseline:
        manifest, controls = panel(args.baseline)
        source = dict(controls=digest(args.baseline))
        samples = {}
        for r in controls:
            g = r["graph"]
            if g in manifest["source"]:
                path = args.sources / f"l4-pilot-{g}" / "rows.bin"
                if digest(path) != manifest["source"][g]["dump_sha256"]:
                    raise ValueError("changed input")
                samples[g] = ("file", path)
            else:
                samples[g] = (g, str(manifest["n"]))
    else:
        binaries.update(builder=digest(args.builder), census=digest(args.census))
        source = dict(
            image=digest(args.image),
            bytes=args.image.stat().st_size,
            rows=args.rows.stat().st_size // 24,
            input=digest(args.rows),
        )
        if args.rows.stat().st_size % 24 or source["rows"] > 10_000_000:
            raise ValueError("invalid or oversized diagnostic source")
        samples = {"adaptive": None}
    meta = dict(
        schema="grid-locality-1",
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
        source=source,
        routes=ROUTES,
        cap=CAP,
        binaries=binaries,
        harness=digest(Path(__file__)),
        compiler="rustc +1.100.0 --edition=2021 -D warnings -O, probe also --cfg feature=footprint",
        platform=platform.system(),
        machine=platform.machine(),
        conditions="one worker, shared CPU and caches, address sets only, no timings",
    )
    with args.out.open("x") as stream:

        def save(row):
            print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)

        save(meta)
        failed = 0
        for graph, input_args in samples.items():
            for route in ROUTES:
                with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
                    temp = Path(directory)
                    if input_args is None:
                        outcome = run_large(args, route, temp)
                    else:
                        outcome = attempt(
                            args.exe, route, [*input_args, temp / "scratch"]
                        )
                save(dict(graph=graph, route=route, **outcome))
                failed += int("error" in outcome)
                print(graph, route, outcome.get("error", "ok"), flush=True)
        final = dict(probe=digest(args.exe))
        if not args.baseline:
            final.update(builder=digest(args.builder), census=digest(args.census))
        save(dict(failed=failed, unchanged=binaries == final))


def verify_summary(e):
    for probe in ("slot", "post", *(f"seek{i}" for i in range(6))):
        n = e["probes" if probe in ("slot", "post") else "seeks"]
        for metric in ("read", "wire64", "wire4096", "live64", "live4096"):
            values = [
                e[f"{probe}_{metric}_{suffix}"]
                for suffix in ("p50", "p95", "p99", "max")
            ]
            if (
                values != sorted(values)
                or values[0] <= 0
                or not values[-1] <= e[f"{probe}_{metric}_sum"] <= n * values[-1]
            ):
                raise ValueError("invalid footprint summary")
        for representation in ("wire", "live"):
            if (
                e[f"{probe}_{representation}4096_sum"]
                > e[f"{probe}_{representation}64_sum"]
            ):
                raise ValueError("page count exceeded line count")


def verify_large(e, source):
    c, b = e["census"], e["construction"]
    if (
        c["cap"] != CAP
        or c["giants"]
        or c["source"] != source["rows"]
        or c["rows"] != e["n"]
        or any(
            c[k] != b[k]
            for k in (
                "rows",
                "source",
                "subjects",
                "giants",
                "tokens",
                "heads",
                "patches",
                "extensions",
                "batches",
                "spill",
            )
        )
        or any(
            b[k] != e[k]
            for k in (
                "heads",
                "labels",
                "tokens",
                "bytes",
                "payload",
                "framing",
                "replicas",
            )
        )
        or b["navigation"] != e["nav"]
        or b["length"] != e["bytes"]
        or b["spill"] != b["scratch"]
        or b["spill"] != 24 * e["tokens"]
        or b["runs"] != (e["tokens"] + CAP - 1) // CAP
        or b["process_peak_bytes"] > 2 << 30
        or c["process_peak_bytes"] > 1 << 30
    ):
        raise ValueError("construction, census, budget or readback mismatch")
    if e["route"] == "carry" and (
        b["image"] != source["image"] or b["bytes"] != source["bytes"]
    ):
        raise ValueError("streamed image diverged from archived reverse build")


def verify(args):
    with args.out.open() as stream:
        meta, *events, footer = map(json.loads, stream)
    source = meta["source"]
    if (
        meta["schema"] != "grid-locality-1"
        or meta["cap"] != CAP
        or meta["routes"] != list(ROUTES)
        or footer != {"failed": 0, "unchanged": True}
    ):
        raise ValueError("incomplete or wrong campaign")
    if args.baseline:
        if source != {"controls": digest(args.baseline)}:
            raise ValueError("control mismatch")
        _, controls = panel(args.baseline)
    else:
        if (
            "controls" in source
            or args.image
            and digest(args.image) != source["image"]
            or args.rows
            and digest(args.rows) != source["input"]
        ):
            raise ValueError("source mismatch")
        controls = [None]
    for old, a, b in zip(controls, events[::2], events[1::2], strict=True):
        if (a["route"], b["route"]) != ROUTES or any(
            a[k] != b[k]
            for k in (
                "n",
                "graph",
                "heads",
                "labels",
                "tokens",
                "verified",
                "probes",
                "seeks",
            )
        ):
            raise ValueError("unmatched routes")
        if old is not None and (
            any(
                a[k] != old[k]
                for k in (
                    "graph",
                    "heads",
                    "labels",
                    "bytes",
                    "payload",
                    "nav",
                    "replicas",
                    "framing",
                    "n",
                    "subjects",
                    *(f"scan{i}" for i in range(6)),
                )
            )
            or a["tokens"] != old["tiles"]
            or any(
                a[k] != b[k]
                for k in ("subjects", "spill", "extensions", "patches", "batches")
            )
            or a["spill"] != a["tokens"] * 24
        ):
            raise ValueError("different grammar, scan, or spill")
        for e in (a, b):
            if (
                e["process_peak_bytes"] > 2 << 30
                or e["bytes"]
                != sum(e[k] for k in ("nav", "payload", "framing", "replicas"))
                or e["verified"] != (1 if e["n"] > 1_000_000 else 6)
                or e["probes"] != min(e["tokens"], 512)
                or e["seeks"] != min(e["n"], 512)
            ):
                raise ValueError("probe count, budget or readback mismatch")
            if old is None:
                verify_large(e, source)
            verify_summary(e)
    print(
        len(events),
        "images",
        sum(e["verified"] for e in events),
        "ordered scans",
        sum(2 * e["probes"] + 6 * e["seeks"] for e in events),
        "verified probes",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    for field in ("baseline", "sources", "exe", "builder", "census", "rows", "image"):
        p.add_argument("--" + field, type=Path)
    args = p.parse_args()
    if args.exe:
        if (
            args.baseline
            and not args.sources
            or not args.baseline
            and not all((args.builder, args.census, args.rows, args.image))
        ):
            p.error(
                "generation needs --baseline and --sources, or --rows --image --builder --census"
            )
        campaign(args)
    verify(args)


if __name__ == "__main__":
    main()
