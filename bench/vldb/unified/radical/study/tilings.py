#!/usr/bin/env python3
"""Measure structural workloads with fixed prices and no timing selection."""

import argparse
from itertools import product
import json
from pathlib import Path
import platform
import re
import subprocess

from ledger import digest, REAL

PROGRESSIONS = tuple(f"period-{rule}-reverse" for rule in ("runs", "stride", "splice"))
PERIODIC = ("cluster", "stripe", "scar", "pure", "mix", "poly", "random", "shift")
LAYOUTS = ("vertical", "horizontal", "minimum", "subject", "label")
JOINT = ("joint", "reuse")
DIRECTORIES = tuple(
    f"span-{shape}-reverse{mode}"
    for shape in ("runs", "minimum")
    for mode in ("", "-search", "-rank")
)
GRAPHS = ("steps", "grid", "comb", "flip", "shift", "hub")


def attempt(exe, layout, source):
    command = [exe, layout, *source]
    if platform.system() == "Darwin":
        command = ["/usr/bin/time", "-lp", *command]
    elif platform.system() == "Linux":
        command = ["/usr/bin/time", "-v", *command]
    try:
        proc = subprocess.run(command, text=True, capture_output=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr[:1400])
        result = {k: int(v) for k, v in (x.split("=", 1) for x in proc.stdout.split())}
        if platform.system() == "Darwin":
            peak = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
            result["process_peak_bytes"] = int(peak[1])
        elif platform.system() == "Linux":
            peak = re.search(
                r"Maximum resident set size \(kbytes\):\s*(\d+)", proc.stderr
            )
            result["process_peak_bytes"] = int(peak[1]) * 1024
        return result
    except Exception as failure:
        return {"error": re.sub(r"/[^\s,']+", "<path>", str(failure))[:1600]}


def campaign(args):
    sources = {}
    graphs = PERIODIC if args.periodic else GRAPHS
    inputs = {graph: (graph, str(args.n)) for graph in graphs}
    if args.sources:
        for graph in REAL:
            folder = args.sources / f"l4-pilot-{graph}"
            info = json.loads((folder / "native.json").read_bytes())
            path = folder / "rows.bin"
            if digest(path) != info["dump_sha256"]:
                raise ValueError("dump changed")
            sources[graph] = info
            inputs[graph] = ("file", path)
    here = Path(__file__).resolve().parent
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=here, text=True
    )
    manifest = dict(
        schema="tile-cost-1",
        graphs=list(inputs),
        layouts=LAYOUTS,
        n=args.n,
        source=sources,
        revision=revision.strip(),
        executable=digest(args.exe),
        compiler="rustc 1.100.0 --edition=2021 -O -D warnings",
        harness=digest(Path(__file__)),
        os=platform.system(),
        machine=platform.machine(),
        conditions="one worker, in-memory, shared CPU and caches, no timings",
    )
    if args.controls:
        manifest.update(
            schema="tile-joint-1", controls=digest(args.controls), layouts=JOINT
        )
    if args.periodic:
        manifest.update(schema="tile-periodic-1", layouts=PROGRESSIONS)
    if args.spans:
        manifest.update(schema="tile-spans-1", layouts=DIRECTORIES)
    if args.pair:
        manifest.update(
            schema="tile-fringe-1", pair=digest(args.pair), layouts=["peel"]
        )
    with args.out.open("x") as stream:

        def save(record):
            print(json.dumps(record, separators=(",", ":")), file=stream, flush=True)

        save(manifest)
        failed = 0
        for graph, layout in product(inputs, manifest["layouts"]):
            result = attempt(args.exe, layout, inputs[graph])
            failed += int("error" in result)
            save(dict(graph=graph, layout=layout, **result))
            print(graph, layout, result.get("error", "ok"), flush=True)
        save(dict(failed=failed, unchanged=manifest["executable"] == digest(args.exe)))


def verify(path):
    with path.open() as stream:
        manifest, *events, footer = map(json.loads, stream)
    expected = list(product(manifest["graphs"], LAYOUTS))
    if (
        manifest["schema"] != "tile-cost-1"
        or manifest["layouts"] != list(LAYOUTS)
        or footer != {"failed": 0, "unchanged": True}
        or [(e["graph"], e["layout"]) for e in events] != expected
    ):
        raise ValueError("incomplete study")
    for graph in manifest["graphs"]:
        entries = {e["layout"]: e for e in events if e["graph"] == graph}
        v, h, m, f, r = (entries[k] for k in LAYOUTS)
        n = manifest["source"][graph]["rows"] if graph in REAL else manifest["n"]
        for event in entries.values():
            if event["n"] != n or event["verified"] != 6 or event["price"] != 3:
                raise ValueError("wrong graph, checks or price")
            if event["bytes"] != sum(
                event[k] for k in ("payload", "nav", "replicas", "framing")
            ):
                raise ValueError("incomplete image charge")
            if event["process_peak_bytes"] > 2 << 30:
                raise ValueError("process exceeds study cap")
            if any(event[k] != v[k] for k in ("runs", "subjects", "labels")):
                raise ValueError("input mismatch")
            if (
                event["tiles"] < m["tiles"]
                or event["f_cost"] < f["f_cost"]
                or event["r_cost"] < r["r_cost"]
            ):
                raise ValueError("a control beats the proposed optimum")
        if (
            m["tiles"] + m["savings"] != h["tiles"]
            or m["tiles"] + m["h"] != v["tiles"] + m["flow"]
            or f["f_cost"] + f["savings"] != h["f_cost"]
            or r["r_cost"] + r["savings"] != v["r_cost"]
        ):
            raise ValueError("min-cut reconstruction mismatch")
        for key in ("conflicts", "v", "h"):
            if len({e[key] for e in (m, f, r)}) != 1:
                raise ValueError("graph changed between cost models")
    print(
        f"{len(events)} images, {len(events) * 6} complete scans, all objectives verified"
    )


def verify_pair(path, controls, fringe=None):
    verify(controls)
    with controls.open() as stream:
        baseline, *fixed, _ = map(json.loads, stream)
    with path.open() as stream:
        manifest, *events, footer = map(json.loads, stream)
    if (
        manifest["schema"] != "tile-joint-1"
        or manifest["controls"] != digest(controls)
        or any(manifest[k] != baseline[k] for k in ("n", "source", "graphs"))
        or manifest["layouts"] != list(JOINT)
        or footer != {"failed": 0, "unchanged": True}
        or [(e["graph"], e["layout"]) for e in events]
        != list(product(manifest["graphs"], JOINT))
    ):
        raise ValueError("incomplete joint study")
    count = len(events)
    if fringe:
        with fringe.open() as stream:
            extra, *trial, end = map(json.loads, stream)
        if (
            extra["schema"] != "tile-fringe-1"
            or extra["layouts"] != ["peel"]
            or extra["pair"] != digest(path)
            or any(
                extra[k] != manifest[k] for k in ("n", "source", "graphs", "controls")
            )
            or end != {"failed": 0, "unchanged": True}
            or [(e["graph"], e["layout"]) for e in trial]
            != list(product(extra["graphs"], ["peel"]))
        ):
            raise ValueError("incomplete fringe study")
        events.extend(trial)
        count = len(trial)
    for graph in manifest["graphs"]:
        reference = [e for e in fixed if e["graph"] == graph]
        pair = [e for e in events if e["graph"] == graph]
        best = min(e["f_cost"] + e["incoming"] for e in reference + pair)
        v, h, m, f, r = reference
        for e in pair:
            if (
                e["verified"] != 6
                or e["price"] != 3
                or e["bytes"]
                != sum(e[k] for k in ("payload", "nav", "replicas", "framing"))
                or e["process_peak_bytes"] > 2 << 30
                or any(e[k] != v[k] for k in ("n", "subjects", "labels"))
            ):
                raise ValueError("joint input, image or budget mismatch")
            budget = 65_536 if e["layout"] != "joint" else 0
            if (
                e["cache"] != budget
                or e["cached_cells"] > budget
                or (not e["cached_cells"] and e["reused"])
                or e["limit"] != 1_000_000
                or not 0 <= e["transitions"] <= e["work"] <= e["limit"]
                or e["irregular"]
                != sum(e[k] for k in ("expanded", "reused", "deferred"))
                or not e["irregular"] <= e["components"] <= e["tiles"]
                or e["reverse"] > e["expanded"]
                or e["solid_edges"] > e["n"]
            ):
                raise ValueError("invalid transfer work or cache charge")
            if (
                e["tiles"] < m["tiles"]
                or e["f_cost"] < f["f_cost"]
                or e["r_cost"] < r["r_cost"]
                or e["fixed"] != h["outgoing"] + v["incoming"]
                or e["objective"] != e["tiles"] * 3 + e["outgoing"] + e["incoming"]
                or e["objective"] != e["f_cost"] + e["incoming"]
                or e["objective"] != e["r_cost"] + e["outgoing"]
                or not e["fixed"] <= e["certificate"] <= e["lower"] <= best
                or (not e["deferred"] and e["lower"] != e["objective"])
            ):
                raise ValueError("invalid recovered objective or bound")
        for key in ("components", "irregular", "solid_edges", "width", "certificate"):
            if len({e[key] for e in pair}) != 1:
                raise ValueError("structural certificate changed with reuse")
        if fringe:
            before, after = pair[1:]
            if (
                any(
                    before[k] != after[k]
                    for k in (
                        "expanded",
                        "reverse",
                        "deferred",
                        "reused",
                        "cached_cells",
                        "transitions",
                        "work",
                    )
                )
                or after["lower"] < before["lower"]
                or after["objective"] > before["objective"]
                or not 0 <= after["peeled"] <= after["n"] - after["solid_edges"]
                or not 0 <= after["improved"] <= after["deferred"]
                or not 0 <= after["resolved"] <= after["deferred"]
                or bool(after["improved"]) != (after["objective"] < before["objective"])
            ):
                raise ValueError("invalid fringe extension")
    print(f"{count} joint images, {count * 6} scans, both objectives checked")


def verify_spans(path, controls):
    verify(controls)
    with controls.open() as stream:
        baseline, *fixed, _ = map(json.loads, stream)
    with path.open() as stream:
        manifest, *events, footer = map(json.loads, stream)
    if (
        manifest["schema"] != "tile-spans-1"
        or manifest["controls"] != digest(controls)
        or any(manifest[k] != baseline[k] for k in ("n", "source", "graphs"))
        or manifest["layouts"] != list(DIRECTORIES)
        or footer != {"failed": 0, "unchanged": True}
        or [(e["graph"], e["layout"]) for e in events]
        != list(product(manifest["graphs"], DIRECTORIES))
    ):
        raise ValueError("incomplete span study")
    for graph in manifest["graphs"]:
        minimum = next(
            e for e in fixed if e["graph"] == graph and e["layout"] == "minimum"
        )
        images = [e for e in events if e["graph"] == graph]
        if any(
            minimum[k] != images[3][k]
            for k in (
                "n",
                "labels",
                "subjects",
                "bytes",
                "tiles",
                "outgoing",
                "incoming",
                "f_read",
                "r_read",
            )
        ):
            raise ValueError("old minimum-count image changed")
        for offset in (0, 3):
            trio = images[offset : offset + 3]
            old = trio[0]
            for method, e in enumerate(trio):
                if (
                    e["verified"] != 6
                    or e["price"] != 3
                    or e["bytes"]
                    != sum(e[k] for k in ("payload", "nav", "replicas", "framing"))
                    or e["process_peak_bytes"] > 2 << 30
                    or any(e[k] != minimum[k] for k in ("n", "subjects", "labels"))
                    or any(
                        e[k] != old[k]
                        for k in (
                            "heads",
                            "receivers",
                            "tiles",
                            "replicas",
                            "outgoing",
                            "incoming",
                        )
                    )
                    or e["witnesses"] != images[0]["witnesses"]
                    or any(e[f"found{i}"] != images[0][f"found{i}"] for i in range(6))
                ):
                    raise ValueError("image, memory or query mismatch")
                changed = 0
                for side in ("head", "receiver"):
                    code = e[f"{side}_code"]
                    records = e[f"{side}_records"]
                    if (
                        code not in (0, method)
                        or not 0 <= records < e[side + "s"]
                        or bool(code) != bool(records)
                    ):
                        raise ValueError("incorrect group count or method")
                    changed += int(bool(code))
                if (
                    e["bytes"] > old["bytes"]
                    or (e["bytes"] < old["bytes"]) != bool(changed)
                    or e["framing"]
                    != old["framing"] + changed * 17 * (3 if method == 2 else 1)
                ):
                    raise ValueError("span image charge did not improve")
    print(
        f"{len(events)} directory images, {len(events) * 6} complete scans, sizes and probes verified"
    )


def verify_periodic(path):
    with path.open() as stream:
        manifest, *events, footer = map(json.loads, stream)
    names = PERIODIC + (REAL if manifest["source"] else ())
    if (
        manifest["schema"] != "tile-periodic-1"
        or manifest["graphs"] != list(names)
        or manifest["layouts"] != list(PROGRESSIONS)
        or footer != {"failed": 0, "unchanged": True}
        or [(e["graph"], e["layout"]) for e in events]
        != list(product(names, PROGRESSIONS))
    ):
        raise ValueError("incomplete progression study")
    for graph in names:
        images = [e for e in events if e["graph"] == graph]
        base, whole, cut = images
        n = manifest["source"][graph]["rows"] if graph in REAL else manifest["n"]
        if base["period"] != 1 or not cut["tiles"] <= whole["tiles"] <= base["tiles"]:
            raise ValueError("additional cuts lost optimality")
        for e in images:
            if (
                e["verified"] != 6
                or e["price"] != 3
                or e["samples"] != min(1024, n)
                or e["n"] != n
                or e["process_peak_bytes"] > 2 << 30
                or e["bytes"]
                != sum(e[k] for k in ("payload", "nav", "replicas", "framing"))
                or any(
                    e[k] != base[k]
                    for k in (
                        "subjects",
                        "labels",
                        "outgoing",
                        "witnesses",
                        "mixed",
                        "matches",
                        "predicate_edges",
                        "positive",
                    )
                )
                or any(e[f"found{i}"] != base[f"found{i}"] for i in range(6))
            ):
                raise ValueError("input, answer, image or budget mismatch")
            if (
                not 1 <= e["period"] < e["subjects"]
                or (e["period"] == 1) != (e["tiles"] == base["tiles"])
                or e["period"] == 1
                and e["bytes"] != base["bytes"]
                or e["incoming"] > base["incoming"]
            ):
                raise ValueError("invalid stride or token gain")
            if (
                e["limit"] != 256 << 20
                or e["reached"] not in (0, 1)
                or (e["bound"] <= e["limit"]) != bool(e["reached"])
                or e["reached"]
                and not 0 < e["tokens"] <= e["predicate_edges"]
            ):
                raise ValueError("invalid reachability outcome")
    admitted = sum(e["reached"] for e in events)
    print(
        f"{len(events)} progression images, {len(events) * 6} scans, {admitted} positive-path results, {len(events) - admitted} budget refusals"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--controls", type=Path)
    parser.add_argument("--pair", type=Path)
    parser.add_argument("--periodic", action="store_true")
    parser.add_argument("--spans", action="store_true")
    parser.add_argument("--n", type=int, default=1_000_000)
    args = parser.parse_args()
    if args.periodic and (
        args.spans or args.controls or args.pair or args.n not in (1600, 1_000_000)
    ):
        parser.error(
            "--periodic requires --n 1600 or 1000000, without other study modes"
        )
    if args.spans and (not args.controls or args.pair):
        parser.error("--spans requires --controls alone")
    if args.pair and not args.controls:
        parser.error("--pair requires --controls")
    if args.exe:
        campaign(args)
    if args.periodic:
        verify_periodic(args.out)
    elif args.spans:
        verify_spans(args.out, args.controls)
    elif args.pair:
        verify_pair(args.pair, args.controls, args.out)
    elif args.controls:
        verify_pair(args.out, args.controls)
    else:
        verify(args.out)


if __name__ == "__main__":
    main()
