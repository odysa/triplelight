#!/usr/bin/env python3
"""Audit a capped POS store, optionally against full menus and a Rust scan."""

import argparse
from contextlib import ExitStack
import csv
import json
import os
from pathlib import Path
import subprocess

if __package__:
    from .pos_coalescing import extent
    from .pos_options import subject_cost
    from .pos_pareto import Action, KINDS, dynamic, load
    from .verify_frames import Index, PARTIAL, PIECE, REFERENCE, check, crc32c
else:
    from pos_coalescing import extent
    from pos_options import subject_cost
    from pos_pareto import Action, KINDS, dynamic, load
    from verify_frames import Index, PARTIAL, PIECE, REFERENCE, check, crc32c


def selected(data):
    size = len(data)
    if size < 27:
        ref = REFERENCE.unpack_from(data)
        return Action("whole", size, ref[3] + ref[5], 1)
    if data[24] in (254, 255):
        kind = "prefix" if data[24] == 254 else "suffix"
        return Action(kind, size, PARTIAL.unpack_from(data, size - PARTIAL.size)[3], 1)
    if data[24] in (250, 251):
        kind = "first" if data[24] == 250 else "last"
        _, source = extent(PIECE.unpack_from(data))
        return Action(kind, size, source, int(source > 0))
    if data[24] in (252, 253):
        source, calls, merged, requests = subject_cost(data)
        if data[24] == 252:
            check(calls == 2 and requests == 1, "missing merged range")
            return Action("merged", size, merged, requests)
        return Action("slice", size, source, calls)
    return Action("inline", size, 0, 0)


def audit(index, rate, calls_per_k, menus=None):
    check(index.capped, "expected capped or protected POS index")
    check(0 <= rate < 2**32 and 0 <= calls_per_k <= 2000, "invalid price or call allowance")
    n = index.blocks
    if menus is not None:
        check(sorted(menus) == list(range(n)), "quadratic oracle requires every logical POS block")
    cap = n * calls_per_k // 1000
    kinds = dict.fromkeys((*KINDS, "first", "last") if index.guarded else KINDS, 0)
    stored = source = calls = score = 0
    for i, start in enumerate(index.offsets):
        crc, raw = index.entry(i)[3:]
        data = index.data[start:start + (raw & 0xFFFFFFFF)]
        check(crc32c(data) == crc, "POS payload CRC mismatch")
        action = selected(data)
        if menus is not None:
            check(action in menus[i], f"block {i} selected unknown option {action}")
        kinds[action.kind] += 1
        stored += action.stored
        source += action.source
        calls += action.calls
        score += action.cost(rate)
    check(calls <= cap, "donor calls exceeded cap")
    optimum = None
    if menus is not None:
        optimum = dynamic([menus[i] for i in range(n)], rate)[cap]
        if index.guarded:
            check(score >= optimum, "protected plan below unrestricted optimum")
        else:
            check(optimum == score, f"suboptimal capped plan {score} vs {optimum}")
    return dict(magic=index.magic.decode(), identity=index.identity, rows=index.count, blocks=n,
                rate=rate, calls_per_k=calls_per_k, cap=cap, stored=stored, source=source,
                calls=calls, cost=score, optimum=optimum, **kinds)


def trace(probe, store, result):
    # A runtime coalescing override must not change a persisted plan.
    scans = []
    digest = None
    for gap in (0, 128, 65535):
        output = subprocess.run(
            [probe, store], stdout=subprocess.PIPE, check=True, text=True,
            env={**os.environ, "TRIPLELIGHT_TRACE_BLOCK_CACHE": "1", "TL_POS_COALESCE_BYTES": str(gap)},
        )
        rows = list(csv.DictReader(output.stdout.splitlines()))
        check(len(rows) == 2, "expected one cold and one warm block-cache pass")
        for i, row in enumerate(rows):
            digest = digest or row["sha256"]
            check(int(row["store"]) == 0 and int(row["pass"]) == i
                  and int(row["rows"]) == result["rows"] and row["sha256"] == digest,
                  "scan order or row mismatch")
            if i == 0:
                fields = ("pos_reads", "pos_bytes", "osp_reads", "osp_bytes")
                target = ("blocks", "stored", "calls", "source")
                check([int(row[k]) for k in fields] == [result[k] for k in target], "scan cost mismatch")
            scans.append(dict(gap=gap, **row))
    return scans


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("--rate", type=int, default=1000)
    parser.add_argument("--calls-per-k", type=int, required=True)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--options", type=Path)
    parser.add_argument("--endpoints", type=Path)
    parser.add_argument("--label")
    args = parser.parse_args()
    with ExitStack() as stack:
        index = Index(args.store / "pos", stack)
        menus = None
        if args.options:
            codec = "all" if index.adaptive else "v5"
            options = load(args.options)
            key = args.label, codec
            menus = options.get(key)
            check(menus, "missing full option group for this label and codec")
            if index.guarded:
                if __package__:
                    from .pos_guard import extend, load_endpoints
                else:
                    from pos_guard import extend, load_endpoints
                check(args.endpoints, "guard verification also needs endpoint costs")
                extra = load_endpoints(args.endpoints, options)
                menus = dict(zip(menus, extend(menus, key, extra, "both"), strict=True))
        result = audit(index, args.rate, args.calls_per_k, menus)
    if args.probe:
        result["scans"] = trace(args.probe, args.store, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
