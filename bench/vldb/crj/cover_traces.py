#!/usr/bin/env python3
"""Capture private ordered traces for the registered tiny reachability cases."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from trials import FILES, attempt, controls, inputs, require, session
from worker import worker_env

ARMS = ("meeting", "cover", "cover-reverse", "matched")


def aligned(original, trace):
    """Map fixture labels to this execution's terms, including query-local IDs.

    Meeting resolves distinct pairs in encounter order. Relabel the full
    input bag from that separate worker before inspecting the staged arms.
    """
    roles = {}
    ordered = dict.fromkeys(map(tuple, original["pairs"]))
    for (x, y), (a, b) in zip(ordered, trace["pairs"], strict=True):
        require(roles.setdefault(x, a) == a and roles.setdefault(y, b) == b, "unstable IDs")
    require(len(roles) == len(set(roles.values())), "distinct terms collapsed")
    require(all(original[k] == trace[k] for k in ("plus", "inverse")), "path changed")
    return dict(original, pairs=[[roles[x], roles[y]] for x, y in original["pairs"]])


def capture(args):
    out = args.private.resolve()
    out.mkdir(mode=0o700)
    binary = args.release.resolve() / FILES[args.mode]
    dump = args.release.resolve() / "crj-graph"
    config = argparse.Namespace(
        suite=args.suite, store=args.store, wd=None, timeout=20, grace=2, startup_timeout=120,
        max_bytes=32 << 20, max_rows=100000, memory_mb=32, cache_mb=32,
    )
    dataset, cases = inputs(config)
    require(dataset["split"] == "tiny", "use the registered tiny suite")
    fresh = worker_env(argparse.Namespace())
    graph = subprocess.check_output([dump, args.store, "urn:crj:edge"], env=fresh, timeout=60)
    (out / "graph.json").write_bytes(graph)
    batches = [json.loads(line) for line in (args.suite / "batches.jsonl").read_bytes().splitlines()]
    ordered = []
    for arm in ARMS:
        vars(config).update(controls(arm))
        config.trace_path = out / f"{arm}.trace"
        config.dispatch_path = out / f"{arm}.dispatch"
        config.trace_path.touch(mode=0o600, exist_ok=False)
        with (config.trace_path.open("r+b") as trace, config.dispatch_path.open("x+b") as dispatch,
              (out / f"{arm}.attempts").open("x") as log, session(args.mode, binary, config) as worker):
            for case in cases:
                if "oracle_index" not in case[3]:
                    continue
                i = case[3]["oracle_index"]
                sample = attempt(worker, case, config.max_rows)
                stats = [json.loads(line) for line in dispatch]
                records = [json.loads(line) for line in trace]
                print(json.dumps(dict(**sample, batches=stats), separators=(",", ":")), file=log, flush=True)
                require(sample["status"] == "ok" and len(stats) == len(records) == 1
                        and stats[0]["reason"] == "eligible", f"incomplete {arm} {case[0]}")
                if arm == "meeting":
                    require(i == len(ordered), "changed batch order")
                    ordered.append(aligned(batches[i], records[0]))
                else:
                    require(set(map(tuple, records[0]["pairs"])) == set(map(tuple, ordered[i]["pairs"])),
                            "staged demand changed")
        if arm == "meeting":
            require(len(ordered) == len(batches), "missing original batch")
            with (out / "batches.jsonl").open("x") as output:
                for data in ordered:
                    print(json.dumps(data, separators=(",", ":")), file=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    for name in ("release", "suite", "store"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--mode", choices=FILES, required=True)
    os.environ["RAYON_NUM_THREADS"] = "1"
    capture(parser.parse_args())
