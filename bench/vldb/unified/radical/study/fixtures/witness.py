#!/usr/bin/env python3
"""Recheck shortest positive witnesses under the prior fixed demands."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tilings import attempt, verify_periodic


def digest(path):
    with path.open("rb") as stream:
        h = sha256()
        while block := stream.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def baseline(path):
    verify_periodic(path)
    with path.open() as stream:
        manifest, *records, _ = map(json.loads, stream)
    return manifest, records


def cases(args):
    if args.baseline:
        manifest, records = baseline(args.baseline)
        for graph, info in manifest["source"].items():
            source = args.sources / f"l4-pilot-{graph}" / "rows.bin"
            if digest(source) != info["dump_sha256"]:
                raise ValueError("unrecognized input")
        for old in records:
            graph = old["graph"]
            if graph in manifest["source"]:
                sample = ("file", args.sources / f"l4-pilot-{graph}" / "rows.bin")
            else:
                sample = (graph, str(manifest["n"]))
            yield graph, old["layout"].removeprefix("period-"), sample
    else:
        query = (str(args.predicate),) if args.predicate is not None else ()
        yield "adaptive", "runs-reverse", ("file", args.rows, args.image, *query)


def campaign(args):
    trials = list(cases(args))
    source = (
        {"baseline": digest(args.baseline)}
        if args.baseline
        else {
            "image": digest(args.image),
            "input": digest(args.rows),
            "rows": args.rows.stat().st_size // 24,
            "bytes": args.image.stat().st_size,
            "predicate": args.predicate,
        }
    )
    meta = dict(
        schema="ordered-positive-1",
        source=source,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
        executable=digest(args.exe),
        harness=digest(Path(__file__)),
        compiler="rustc 1.100.0 --edition=2021 -O -D warnings",
        platform=platform.system(),
        machine=platform.machine(),
        conditions="one worker, in-memory, shared CPU and caches, no timings",
    )
    if args.shared:
        meta.update(schema="ordered-shared-1", control=digest(args.shared))
    with args.out.open("x") as stream:

        def save(record):
            print(json.dumps(record, separators=(",", ":")), file=stream, flush=True)

        save(meta)
        failed = 0
        for graph, layout, sample in trials:
            variant = "shared-" + layout if args.shared else layout
            result = attempt(args.exe, variant, sample)
            failed += int("error" in result)
            save(dict(graph=graph, layout=layout, **result))
            print(graph, layout, result.get("error", "ok"), flush=True)
        save(dict(failed=failed, unchanged=meta["executable"] == digest(args.exe)))


def verify(args):
    with args.out.open() as stream:
        meta, *events, footer = map(json.loads, stream)
    schema = "ordered-shared-1" if args.shared else "ordered-positive-1"
    if meta["schema"] != schema or footer != {
        "failed": 0,
        "unchanged": True,
    }:
        raise ValueError("incomplete study")
    source = meta["source"]
    if args.baseline:
        if source != {"baseline": digest(args.baseline)}:
            raise ValueError("wrong baseline")
        _, controls = baseline(args.baseline)
        for old, e in zip(controls, events, strict=True):
            if e["layout"] != old["layout"].removeprefix("period-") or any(
                e[k] != old[k]
                for k in (
                    "graph",
                    "n",
                    "period",
                    "bytes",
                    "predicate_edges",
                    "positive",
                    "limit",
                )
            ):
                raise ValueError("input, physical layout or answer mismatch")
    else:
        if len(events) != 1 or "baseline" in source:
            raise ValueError("missing baseline or incorrect saved-image study")
        e = events[0]
        if (
            e["n"] != source["rows"]
            or e["bytes"] != source["bytes"]
            or e["period"] != 1
            or source["predicate"] is not None
            and e["predicate"] != source["predicate"]
            or args.image
            and digest(args.image) != source["image"]
            or args.rows
            and digest(args.rows) != source["input"]
        ):
            raise ValueError("saved-image identity mismatch")
    if args.shared:
        if meta.get("control") != digest(args.shared):
            raise ValueError("unrecognized proof baseline")
        previous = argparse.Namespace(
            **(vars(args) | dict(shared=None, out=args.shared, exe=None))
        )
        verify(previous)
        with args.shared.open() as stream:
            earlier, *observations, _ = map(json.loads, stream)
        if earlier["source"] != source:
            raise ValueError("changed data")
        for old, e in zip(observations, events, strict=True):
            if any(
                old[k] != e[k]
                for k in old
                if not k.startswith("jump_") and k != "process_peak_bytes"
            ):
                raise ValueError("literal search changed under sharing")
    accepted = 0
    for e in events:
        if (
            e["verified"] != 1
            or not 17 <= e["pairs"] <= 17**2
            or e["positive"] < e["pairs"]
            or e["process_peak_bytes"] > 2 << 30
            or e["limit"] != 256 << 20
        ):
            raise ValueError("query or memory failure")
        for tag in ("each", "memo" if args.shared else "jump"):
            done = e[f"{tag}_accepted"]
            if done not in (0, 1) or done != int(e[f"{tag}_bound"] <= e["limit"]):
                raise ValueError("invalid refusal")
            accepted += done
            if done and (
                e[f"{tag}_count"] != e["positive"]
                or e[f"{tag}_expanded"] > e[f"{tag}_scheduled"]
                or e[f"{tag}_links"] > e[f"{tag}_scheduled"]
                or not 1 <= e[f"{tag}_matches"] <= e["pairs"]
            ):
                raise ValueError("invalid head search")
        if args.shared:
            if e["memo_accepted"]:
                check_shared(e)
            continue
        if e["each_accepted"] != e["jump_accepted"]:
            raise ValueError("different budget outcome")
        if e["each_accepted"] and (
            any(
                e[f"each_{k}"] != e[f"jump_{k}"]
                for k in (
                    "bound",
                    "sources",
                    "targets",
                    "matches",
                    "links",
                    "scheduled",
                    "expanded",
                    "sort",
                    "buffer",
                )
            )
            or e["each_jumps"]
            or e["jump_probes"] > e["each_probes"]
            or e["jump_transitions"] > e["each_transitions"]
        ):
            raise ValueError("jump changed queue, proof or allocation")
    print(
        f"{len(events)} graphs and layouts, {accepted} checked proofs, {2 * len(events) - accepted} budget refusals"
    )


def check_shared(e):
    if (
        not 0 <= e["memo_ranges"] <= e["memo_slots"] <= e["predicate_edges"]
        or not 0
        <= e["memo_objects"]
        <= e["memo_probes"]
        <= e["memo_sources"] * e["predicate_edges"]
        or not 0 <= e["memo_successors"] <= e["n"]
        or e["memo_transitions"] > e["n"] * e["memo_sources"]
        or not 0 <= e["memo_heads"] <= e["memo_expanded"]
        or e["memo_jumps"]
    ):
        raise ValueError("violated transition or space bound")
    if e["each_accepted"] and (
        any(
            e[f"each_{k}"] != e[f"memo_{k}"]
            for k in (
                "sources",
                "targets",
                "matches",
                "links",
                "scheduled",
                "expanded",
                "sort",
            )
        )
        or e["memo_probes"] + e["memo_skipped"] != e["each_probes"]
        or e["memo_transitions"] > e["each_transitions"]
    ):
        raise ValueError("projection changed queue, proof or candidate accounting")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--exe", type=Path)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--sources", type=Path)
    p.add_argument("--shared", type=Path)
    p.add_argument("--rows", type=Path)
    p.add_argument("--image", type=Path)
    p.add_argument("--predicate", type=int)
    args = p.parse_args()
    if args.baseline and (args.image or args.rows or args.predicate is not None):
        p.error("choose either a baseline or a saved image")
    if args.exe and not (args.baseline or args.image and args.rows):
        p.error("generation requires a baseline or both --image and --rows")
    if args.exe:
        campaign(args)
    verify(args)


if __name__ == "__main__":
    main()
