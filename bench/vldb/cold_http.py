#!/usr/bin/env python3
"""Measure process-cold and repeated full HTTP drains on LUBM100 Q14 and WatDiv100 C3.

Use bare build-disk directories, one or both. An untimed checked request primes
the OS page cache. See cold_http.md for the two CPU scopes and limitations.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import time

from http_cost import measure_start
from modes import sha256

BENCH = Path(__file__).resolve().parent.parent
# run_queries.canonical typed multisets for the generated qualification datasets.
ANSWERS = {
    "q14": [795970, "dc05cbd8def83967cc7132829f4560f5c84f4476636b8a39fd54947d483cdbe1"],
    "C3": [400734, "c979dee1c31063804d74421492714221813900c0f96e45fc201e6846f10d41fc"],
}


def compare(binaries, store, name, query, order, warm):
    # Prime once on a disposable baseline server. Every timed body must match
    # this typed reference exactly, including row order and duplicate bindings.
    wire, prime, _ = measure_start(binaries["A"], store, name, query, 1, answer=ANSWERS[name])
    result = dict(answer=ANSWERS[name], wire_sha256=wire, bytes=prime["bytes"])
    for phase, count in (("cold", 1), ("warm", warm + 1)):
        starts = result[phase] = dict(A=[], B=[])
        for tag in order:
            _, sample, wall = measure_start(binaries[tag], store, name, query, count, expected=wire)
            sample["first_ms"] = wall[0]
            summary = f"{wall[0]:.3f} ms first"
            if phase == "warm":
                sample.update(warm_ms=wall[1:], warm_median_ms=statistics.median(wall[1:]))
                summary += f" {sample['warm_median_ms']:.3f} ms warm median"
            starts[tag].append(sample)
            print(name, phase, tag, summary,
                  f"{sample['server_cpu_ms_per_request']:.3f} ms CPU/request", sample["server_peak_kib"], "KiB",
                  flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--lubm", type=Path, help="UBA LUBM100 base")
    parser.add_argument("--watdiv", type=Path, help="WatDiv scale factor 100 base")
    parser.add_argument("--blocks", type=int, default=3, help="ABBA blocks per query and phase")
    parser.add_argument("--warm", type=int, default=5, help="additional requests on each warm server")
    args = parser.parse_args(argv)
    if args.blocks < 1 or args.warm < 1 or not (args.lubm or args.watdiv):
        parser.error("provide at least one store and positive block and warm counts")
    binaries = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    output = args.output.resolve()
    cases = {}
    for suite, name, store in (("lubm", "q14", args.lubm), ("watdiv", "C3", args.watdiv)):
        if store is None:
            continue
        if not (store / "MANIFEST").is_file() or (store / "CURRENT").exists():
            parser.error(f"provide the immutable build-disk output for {suite}")
        if output.is_relative_to(store.resolve()) or output in binaries.values():
            parser.error("use a separate output path outside the store")
        cases[name] = (store, BENCH / suite / f"{name}.rq")

    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        kernel=platform.release(), platform=sys.platform, boot=boot.read_text().strip() if boot.exists() else None,
        rayon_num_threads=os.environ.get("RAYON_NUM_THREADS"), cache_mib=6144, stats=False,
        order="ABBA" * args.blocks, warm=args.warm, prime="one checked baseline drain per query before timing",
        cpu_scope="whole server lifetime including startup, one cold request or first plus all warm requests",
        binary_sha256={tag: sha256(binary) for tag, binary in binaries.items()},
        manifest_sha256={name: sha256(store / "MANIFEST") for name, (store, _) in cases.items()},
        query_sha256={name: sha256(path) for name, (_, path) in cases.items()},
        queries={},
    )
    for name, (store, path) in cases.items():
        query = path.read_bytes().decode("utf-8")
        report["queries"][name] = compare(binaries, store, name, query, report["order"], args.warm)
    output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
