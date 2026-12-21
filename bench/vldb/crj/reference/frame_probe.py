#!/usr/bin/env python3
"""One read-only, bounded scalar worker with private traversal details suppressed."""
import argparse
import json
import os
from pathlib import Path
import platform
import tempfile

from closed_probe import (TRIPLES, additions, cases, check_body, digest, graph, manifest,
                          session, typed_count)
from dispatch import FRAME_POLICIES, FRONTIERS

IDS = ("c2rpqs/124", "c2rpqs/127", "c2rpqs/234", "c2rpqs/143")
REFERENCE = Path(__file__).resolve().parents[3] / "results/crj-reference/independent-v1.json"


def query(case):
    text = case.query.replace(b"SELECT * WHERE", b"SELECT (COUNT(*) AS ?n) WHERE", 1)
    if text == case.query:
        raise ValueError("expected a SELECT * input")
    return text


def run(args):
    if args.frontier and args.policy not in ("meeting", "carry"):
        raise ValueError("frontier requires frame meeting or carry")
    os.environ["RAYON_NUM_THREADS"] = "1"
    args.max_rows, args.max_bytes = 1, 4096
    args.cache_mb, args.memory_mb, args.timeout = 128, 1024, 60
    args.grace, args.startup_timeout, args.expected_triples = 2, 180, TRIPLES
    args.crj = "meeting"
    pool = {c.key: c for c in cases(args.source, "full")}
    selected = [pool[key] for key in IDS]
    raw = REFERENCE.read_bytes()
    expected = json.loads(raw)
    header = manifest(selected, "frame-scalar-v1") | graph(False)
    if (expected["hdt_sha256"] != header["source_hdt_sha256"] or expected["expected_triples"] != TRIPLES
            or any(header[k] != expected[k] for k in ("graph_variant", "mapping_sha256", "source_commit",
                                                      "source_sha256", "dataset"))
            or any(digest(c.query) != expected["query_sha256"][c.key] for c in selected)):
        raise ValueError("wrong graph variant or WDBench source")
    header.update(expected_triples=TRIPLES, reference_sha256=digest(raw), threads=1, mode="ids",
                  memory_mib=args.memory_mb, cache_mib=args.cache_mb, strategy=args.crj,
                  policy=args.policy, ordered=args.verify_order, repeat=args.repeat, kernel=platform.release(), arch=platform.machine(),
                  binary_sha256=digest(args.binary.read_bytes()),
                  store_sha256=digest((args.store / "MANIFEST").read_bytes()))
    if args.frontier:
        header.update(frontier=args.frontier)
    with tempfile.TemporaryDirectory(prefix="frame-") as tmp, args.output.open("x") as stream:
        print(json.dumps(header, separators=(",", ":")), file=stream, flush=True)
        root = Path(tmp)
        args.dispatch_path = root / "dispatch.jsonl"
        args.frame = None if args.policy == "off" else args.policy
        args.frame_order = args.verify_order
        with session("ids", args.binary.resolve(), args) as worker:
            offsets = {}
            for case in selected:
                text = query(case)
                target = typed_count(expected["answers"][case.key][0])
                for i in range(args.repeat):
                    sample, body = worker.ask(text)
                    if body is not None:
                        sample.update(check_body(body, {"n"}, 1, sample.get("id_rows")))
                        sample["agrees"] = sample.get("typed") == target
                    sample.update(id=case.key, repeat=i, query_sha256=digest(text),
                                  demand=additions(args.dispatch_path, offsets))
                    print(json.dumps(sample, separators=(",", ":")), file=stream, flush=True)
                    print(case.key, i, sample["status"], sample.get("agrees"),
                          [(d["events"], d["seeks"]) for d in sample["demand"]], flush=True)
                    if sample.get("agrees") is False:
                        raise ValueError("wrong scalar")
        if (digest(args.binary.read_bytes()) != header["binary_sha256"]
                or digest((args.store / "MANIFEST").read_bytes()) != header["store_sha256"]):
            raise ValueError("changed worker or store")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("store", "source", "binary", "output"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--policy", default="off", choices=("off", *FRAME_POLICIES))
    ap.add_argument("--frontier", choices=FRONTIERS)
    ap.add_argument("--verify-order", action="store_true")
    ap.add_argument("--repeat", type=int, default=1, choices=range(1, 5))
    run(ap.parse_args())
