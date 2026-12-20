#!/usr/bin/env python3
"""Reproduce local, single-worker feasibility checks. No cache eviction or latency claim."""
import argparse
import json
import os
from pathlib import Path
import platform
import shlex
import sys
import tempfile
import time

WD = Path(__file__).resolve().parents[2] / "wdbench"
sys.path.insert(0, str(WD))
from prepare import cases, digest, manifest
from run import TRIPLES, check_body, graph, reference
from worker import session

ARMS = ("baseline", "disabled", "meeting", "domain", "vertices", "components", "count")
COUNT_ARMS = ("count", "packed", "grouped", "interval", "regular", "compressed")


def typed_count(size):
    cell = {"type": "literal", "value": str(size), "datatype": "http://www.w3.org/2001/XMLSchema#integer"}
    body = {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": cell}]}}
    return check_body(json.dumps(body).encode(), {"n"}, 1, 1)["typed"]


def launch(args, arm, root, diagnostics=True):
    # Run the same pre- and post-patch worker protocol. The common worker
    # sanitizes inherited options. Set only this experiment's two switches.
    binary = args.baseline if arm == "baseline" else args.binary
    args.crj = None if arm in ("baseline", "disabled") else "meeting"
    if arm in ("baseline", "disabled", "meeting"):
        return binary
    wrapper = root / "worker"
    script = "#!/bin/sh\n" + f"export TL_CRJ_CLOSED={shlex.quote(arm)}\n"
    if diagnostics:
        script += f"export TL_CRJ_CLOSED_LOG={shlex.quote(str(root / 'support.jsonl'))}\n"
        args.dispatch_path = root / "demand.jsonl"
    wrapper.write_text(script + f'exec {shlex.quote(str(binary.resolve()))} "$@"\n')
    wrapper.chmod(0o700)
    return wrapper


def additions(path, offsets):
    if not path.exists():
        return []
    with path.open() as source:
        source.seek(offsets.get(path, 0))
        records = [json.loads(line) for line in source]
        offsets[path] = source.tell()
        return records


def trial(args, case, expected, out):
    specs = [(case.query, case.variables, expected)]
    if args.include_count:
        query = case.query.replace(b"SELECT * WHERE", b"SELECT (COUNT(*) AS ?n) WHERE", 1)
        if query == case.query:
            raise ValueError("missing SELECT projection")
        specs.append((query, {"n"}, typed_count(expected[0])))
    for arm in args.arms:
        with tempfile.TemporaryDirectory(prefix="closed-") as tmp:
            root = Path(tmp)
            args.dispatch_path = None
            binary = launch(args, arm, root)
            with session(args.mode, binary, args) as engine:
                offsets = {}
                for query, variables, answer in specs:
                    for i in range(args.repeat):
                        sample, body = engine.ask(query)
                        if body is not None:
                            sample.update(check_body(body, variables, args.max_rows, sample.get("id_rows")))
                            sample["agrees"] = sample.get("typed") == answer
                        sample.update(arm=arm, iteration=i, query_sha256=digest(query),
                                      form="select" if query == case.query else "count",
                                      support=additions(root / "support.jsonl", offsets),
                                      demand=additions(root / "demand.jsonl", offsets))
                        print(json.dumps(sample, separators=(",", ":")), file=out, flush=True)
                        print(arm, sample["form"], i, sample["status"], sample.get("agrees"), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("store", "source", "binary", "reference", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--mode", choices=("http", "ids"), required=True)
    p.add_argument("--arms", nargs="+", choices=ARMS + COUNT_ARMS[1:])
    p.add_argument("--memory-mb", type=int, default=1024)
    p.add_argument("--cache-mb", type=int, default=512)
    p.add_argument("--repeat", type=int, default=2)
    p.add_argument("--include-count", action="store_true")
    args = p.parse_args()
    if not args.arms:
        args.arms = ARMS if args.baseline else ARMS[1:]
    if "baseline" in args.arms and not args.baseline:
        p.error("the baseline arm requires --baseline")
    if min(args.memory_mb, args.cache_mb, args.repeat) <= 0:
        p.error("positive budgets and repetition count required")
    args.max_bytes, args.max_rows = 32 << 20, 100_000
    args.timeout, args.grace, args.startup_timeout = 60, 2, 180
    args.expected_triples = TRIPLES
    os.environ["RAYON_NUM_THREADS"] = "2"
    case = next(c for c in cases(args.source, "full") if c.key == "paths/201")
    info = manifest([case], "closed-feasibility-v1") | graph(False)
    info.update(expected_triples=TRIPLES, threads=2, kernel=platform.release(),
                arch=platform.machine(), mode=args.mode, arms=args.arms,
                baseline=digest(args.baseline.read_bytes()) if args.baseline else None,
                binary=digest(args.binary.read_bytes()), store=digest((args.store / "MANIFEST").read_bytes()),
                cache_mib=args.cache_mb, memory_mib=args.memory_mb, repeat=args.repeat,
                max_rows=args.max_rows, max_bytes=args.max_bytes, timeout=args.timeout,
                include_count=args.include_count, timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    expected = reference(args.reference, info)[case.key]
    if info["cross_variant"]:
        p.error("use a reference for the identical graph variant")
    args.output.mkdir()
    with (args.output / "manifest.json").open("x") as out:
        print(json.dumps(info, indent=2), file=out)
    with (args.output / "samples.jsonl").open("x") as out:
        trial(args, case, expected, out)


if __name__ == "__main__":
    main()
