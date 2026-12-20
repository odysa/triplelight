#!/usr/bin/env python3
"""Generate one product per private store, verify typed answers and replay CRJ traces.

This is an instrumented correctness experiment. The public output contains
only fixed workload names, counts, ratios, statuses and file digests.
"""
from argparse import ArgumentParser, Namespace
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2]), str(HERE.parent / "wdbench")]
from bench.vldb.crj.oracle.graph import Graph, LimitExceeded
from bench.vldb.crj.strips.replay import assess as strips
from bench.vldb.crj.twolabel.replay import assess as unbounded
from bench.vldb.crj.workloads.products import FAMILIES, fixture
from run import check_body, session, unique_object
from worker import worker_env

PLANS = {"retire": "paired", "hub": "hub", "two": "two", "matching": "hub", "two_matched": "two"}
BINARY = {"http": "triplelight", "ids": "wdbench-ids"}
MATCHED = {"matching", "two_matched"}


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def write_json(path, data):
    with path.open("x") as out:
        json.dump(data, out, sort_keys=True, separators=(",", ":"))
        out.write("\n")


def read_one(path):
    lines = path.read_bytes().splitlines()
    if len(lines) != 1:
        raise ValueError("expected one complete batch")
    return json.loads(lines[0], object_pairs_hook=unique_object)


def workload(family, n):
    """Add the exact strip-replay loss and a forced transpose to the original families."""
    if family == "replay":
        if n < 2 or n*(n-1) + 2*n - 1 > 100_000:
            raise ValueError("replay needs at least two rows and at most 100,000 triples")
        _, query, meta = fixture("negative", n)
        stem = f"urn:crj:product:replay-{n}"
        links = {(f"{stem}:s{i}", "urn:crj:left", stem) for i in range(n)}
        for j in range(n-1):
            t = f"{stem}:t{j}"
            links.add((t, "urn:crj:right", stem))
            links.update((f"{stem}:u{i}", "urn:crj:edge", t) for i in range(n))
        return links, query.replace(b"negative-", b"replay-"), 0, meta["typed"], [n, n-1]
    if n < 1 or n > 100_000:
        raise ValueError("size outside the tiny graph limit")
    transpose = family == "transposed"
    links, query, meta = fixture("skew" if transpose else family, n)
    sizes = [meta["sources"], meta["targets"]]
    if transpose:
        query = query.replace(b"?s <urn:crj:edge>+ ?t", b"?t ^<urn:crj:edge>+ ?s")
        sizes.reverse()
    if len(links) > 100_000:
        raise ValueError("exporter accepts at most 100,000 triples")
    return links, query, meta["expected_count"], meta["typed"], sizes


def prepare(path, family, n, binaries, timeout):
    links, query, count, typed, sizes = workload(family, n)
    source, store = path / "graph.nt", path / "store"
    source.write_text("".join(f"<{s}> <{p}> <{t}> .\n" for s, p, t in sorted(links)))
    (path / "query.rq").write_bytes(query)
    with (path / "build.log").open("xb") as log:
        def invoke(cmd, capture=False):
            return subprocess.run(cmd, env=worker_env(Namespace()), timeout=timeout, check=True,
                                  stdout=subprocess.PIPE if capture else log, stderr=log).stdout
        invoke([binaries["triplelight"], "build-disk", source, store, "--build-external"])
        invoke([binaries["triplelight"], "verify", store])

        def export(label):
            data = invoke([binaries["crj-graph"], store, "urn:crj:" + label], True)
            (path / (label + ".json")).write_bytes(data)
            return json.loads(data, object_pairs_hook=unique_object)

        graph = export("edge")
        axes = [export(role) for role in ("left", "right")]
    # Read both endpoint relations separately from the immutable snapshot.
    # Neither the candidate's own fixture nor its pivots select these roots.
    if family == "transposed":
        axes.reverse()
    expected = {"count": count}
    centers = set()
    for role, axis, length in zip(("source", "target"), axes, sizes):
        ids = [s for s, _ in axis["edges"]]
        centers.update(t for _, t in axis["edges"])
        if ids != sorted(set(ids)) or len(ids) != length or axis["nodes"] != graph["nodes"]:
            raise ValueError("inconsistent factor export")
        expected[role + "_ids"] = ids
        expected[role + "_weights"] = [1] * length
    if len(centers) != 1 or sum(sizes) + len(graph["edges"]) != len(links):
        raise ValueError("factor marker or cardinality drift")
    write_json(path / "expected.jsonl", expected)
    files = ("graph.nt", "query.rq", "edge.json", "left.json", "right.json", "expected.jsonl", "store/MANIFEST")
    hashes = {name: digest((path / name).read_bytes()) for name in files}
    return Namespace(store=store, count=len(links), typed=typed, query=query, expected=expected,
                     graph=Graph(graph["nodes"], graph["edges"], graph["predicate_known"]), hashes=hashes)


def compare(label, a, b):
    if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
        raise ValueError(label)


def check(path, config, source, mode, binary, result):
    args = Namespace(cache_mb=config.cache_mb, memory_mb=config.memory_mb, timeout=config.timeout,
                     startup_timeout=config.timeout, grace=2, max_rows=1, max_bytes=1 << 20,
                     store=source.store, expected_triples=source.count, crj="paired", factor=result["policy"],
                     strip=config.strip, strip_retire=config.strip_retire, dispatch_path=path / "dispatch",
                     factor_path=path / "stats", trace_path=path / "trace", trace_factor_path=path / "factors")
    with session(mode, binary, args) as worker:
        row, body = worker.ask(source.query)
    write_json(path / "sample.json", row)
    if body is None:
        return row["status"]
    (path / "body.json").write_bytes(body)
    answer = check_body(body, {"count"}, 1, row.get("id_rows"))
    if answer.get("typed") != source.typed:
        return "typed_mismatch"
    result["typed"] = source.typed
    compare("store drift", digest((source.store / "MANIFEST").read_bytes()), source.hashes["store/MANIFEST"])
    log = read_one(args.dispatch_path)
    if log["fallback"]:
        return "fallback"
    stats = read_one(args.factor_path)
    compare("weighted count", stats["count"], source.expected["count"])
    for k in ("events", "edges", "seeks", "pairs", "rounds", "peak_bytes", "factor_bytes"):
        if k in log:
            if type(log[k]) is not int or log[k] < 0:
                raise ValueError("invalid aggregate")
            result[k] = log[k]
    result["attempt_sha256"] = {p.name: digest(p.read_bytes()) for p in
                                (args.trace_path, args.trace_factor_path, path / "body.json") if p.is_file()}
    if log["trace_omitted"]:
        return "trace_omitted"
    trace = read_one(args.trace_path)
    compare("axis producer", read_one(args.trace_factor_path), source.expected)
    compare("strategy", trace["strategy"], PLANS[args.factor])
    compare("orientation", trace["inverse"], result["family"] in ("inverse", "transposed"))
    compare("closure", trace["plus"], True)
    if config.strip is None:
        compare("uncapped version", trace["v"], 1)
        metrics = unbounded(source.graph, trace, source.expected, 0, matching=args.factor in MATCHED)
    else:
        compare("slots", trace["slots"], config.strip)
        compare("retirement", trace.get("strip_retire", False), config.strip_retire)
        metrics = strips(source.graph, trace, source.expected)
        for key in ("slots", "strips", "transposed", "row_admissions", "column_admissions", "peak_cursors"):
            compare(key, metrics[key], log[key])
        if config.strip_retire or "strip_retire" in log:
            for key in ("strip_retire", "completed_strips", "skipped_strips", "retired_rows", "future_answers"):
                compare(key, metrics[key], log[key])
    for key, value in (("work", log["events"]), ("pivots", log["pairs"]), ("matches", stats["count"]),
                       ("strategy", log["strategy"]), ("rows", log["rows"])):
        compare(key, metrics[key], value)
    result["metrics"] = metrics
    return "verified" if metrics["opt"] is not None else "trace_only"


def run(args):
    private = args.private.resolve()
    private.mkdir(mode=0o700)
    os.environ["RAYON_NUM_THREADS"] = str(args.threads)
    binaries = {k: args.release.resolve() / k for k in {"triplelight", "crj-graph", *(BINARY[m] for m in args.modes)}}
    if args.exporter:
        binaries["crj-graph"] = args.exporter.resolve()
    hashes = {k: digest(v.read_bytes()) for k, v in binaries.items()}
    rows = []
    with (private / "attempts.jsonl").open("x") as ledger:
        for n in args.sizes:
            for family in args.families:
                root = private / f"{family}-{n}"
                root.mkdir()
                try:
                    source = prepare(root, family, n, binaries, args.timeout)
                except Exception:
                    (root / "failure.txt").write_text(traceback.format_exc())
                    source = None
                for mode in args.modes:
                    for policy in args.policies:
                        record = dict(family=family, size=n, policy=policy, mode=mode)
                        path = root / f"{mode}-{policy}"
                        path.mkdir()
                        if source is None:
                            status = "fixture_error"
                        else:
                            record["input_sha256"] = source.hashes
                            try:
                                status = check(path, args, source, mode, binaries[BINARY[mode]], record)
                            except LimitExceeded:
                                status = "oracle_limit"
                            except Exception:
                                (path / "failure.txt").write_text(traceback.format_exc())
                                status = "verification_error"
                        record["status"] = status
                        rows.append(record)
                        print(json.dumps(record), file=ledger, flush=True)
    if hashes != {k: digest(v.read_bytes()) for k, v in binaries.items()}:
        raise ValueError("executable changed during replay")
    statuses = Counter(row["status"] for row in rows)
    report = dict(format="crj-product-replay-v1", revision=args.revision, binaries=hashes, threads=args.threads,
                  timeout_s=args.timeout, cache_mib=args.cache_mb, memory_mib=args.memory_mb,
                  slots=args.strip, strip_retire=args.strip_retire, status=statuses, attempts=rows)
    write_json(args.report, report)
    print(json.dumps(statuses))
    return int(statuses["verified"] != len(rows))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("private", type=Path, help="new restricted directory for generated stores, IDs and trace files")
    p.add_argument("report", type=Path, help="new file for the anonymous summary")
    p.add_argument("--release", required=True, type=Path, help="directory with triplelight, wdbench-ids and crj-graph")
    p.add_argument("--exporter", type=Path, help="override crj-graph location")
    p.add_argument("--revision", required=True)
    p.add_argument("--families", nargs="+", choices=(*FAMILIES, "transposed", "replay"), default=["common", "decoy"])
    p.add_argument("--sizes", nargs="+", type=int, default=[16])
    p.add_argument("--policies", nargs="+", choices=PLANS, default=["retire", "hub", "two"])
    p.add_argument("--modes", nargs="+", choices=BINARY, default=["ids", "http"])
    p.add_argument("--strip", type=int)
    p.add_argument("--strip-retire", action="store_true")
    p.add_argument("--cache-mb", type=int, default=128)
    p.add_argument("--memory-mb", type=int, default=256)
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--timeout", type=int, default=60)
    args = p.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        p.error("give the full measured commit")
    if any(len(set(x)) != len(x) for x in [args.families, args.sizes, args.policies, args.modes]):
        p.error("repeated input would overwrite a private fixture")
    if args.strip is not None and (args.strip < 2 or MATCHED.intersection(args.policies)):
        p.error("a strip requires at least two slots and an unprimed policy")
    if args.strip_retire and args.strip is None:
        p.error("--strip-retire requires --strip")
    if min(*args.sizes, args.threads, args.memory_mb, args.cache_mb, args.timeout) <= 0:
        p.error("expected positive input sizes, threads, resource limits and timeout")
    if args.private.exists() or args.report.exists():
        p.error("use fresh output paths")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
