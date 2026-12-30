#!/usr/bin/env python3
"""Collect WDBench coverage, one complete SELECT per case and mode on a bare disk base."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import platform
import re
import sys
import time

from prepare import cases, digest, manifest
from worker import ANCHOR_POLICIES, physical_controls, physical_options, session
from dispatch import STRATEGIES, capture

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cgroup_v2 import Budget
from run_queries import canonical

DATASET = "10.5281/zenodo.13741626"
TRIPLES = 1_253_567_798
ISOLATED_BNODES = "isolated-v1"


def graph(fixture):
    if fixture:
        return {"dataset": "fixture", "graph_variant": "fixture"}
    raw = Path(__file__).with_name("variant.json").read_bytes()
    plan = json.loads(raw)
    if (plan["dataset"], plan["expected_triples"]) != (DATASET, TRIPLES):
        raise ValueError("unexpected source or graph cardinality")
    return dict(dataset=DATASET, graph_variant=plan["variant"], source_hdt_sha256=plan["hdt_sha256"],
                mapping_sha256=digest(raw))


def unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate JSON key")
    return value


def blank_node_option(parser):
    parser.add_argument("--isolated-bnodes", dest="blank_node_check", action="store_const", const=ISOLATED_BNODES,
                        help="separate diagnostic for bags with at most one distinct blank node per row")


def rename_isolated(rows):
    """Canonicalize blank labels by the multiset of rows incident on each.

    With no edges between different labels, equal signatures describe
    interchangeable groups. Either ordering of a tie yields the same bag.
    """
    groups = {}
    for row in rows:
        labels = {cell["value"] for cell in row.values() if cell["type"] == "bnode"}
        if not labels:
            continue
        if len(labels) > 1:
            return None
        # Keep column names, repeated positions and all nonblank term fields.
        shape = {k: {"type": "bnode"} if v["type"] == "bnode" else v for k, v in row.items()}
        groups.setdefault(labels.pop(), []).append(json.dumps(shape, sort_keys=True, separators=(",", ":")))
    for group in groups.values():
        group.sort()
    names = {label: f"b{i}" for i, label in enumerate(sorted(groups, key=groups.__getitem__))}
    for row in rows:
        for cell in row.values():
            if cell["type"] == "bnode":
                cell["value"] = names[cell["value"]]
    return len(names)


def check_body(body, variables, max_rows, reported_rows, blank_node_check=None):
    """Only complete, fully typed bags enter a comparison."""
    try:
        document = json.loads(body, object_pairs_hook=unique_object)
        names = document["head"]["vars"]
        rows = document["results"]["bindings"]
        if not isinstance(names, list) or len(names) != len(variables) or set(names) != variables:
            return {"status": "invalid_answer"}
        if not isinstance(rows, list) or (reported_rows is not None and reported_rows != len(rows)):
            return {"status": "invalid_answer"}
        if len(rows) > max_rows:
            return {"status": "oversized_rows", "observed_rows": len(rows)}
        has_blanks = False
        for row in rows:
            if not isinstance(row, dict) or not row.keys() <= variables:
                return {"status": "invalid_answer"}
            for cell in row.values():
                if not isinstance(cell, dict) or not isinstance(cell.get("value"), str):
                    return {"status": "invalid_answer"}
                extra = cell.keys() - {"type", "value"}
                if cell["type"] == "bnode":
                    if blank_node_check != ISOLATED_BNODES:
                        return {"status": "unsupported_bnode"}
                    if extra or not cell["value"]:
                        return {"status": "invalid_answer"}
                    has_blanks = True
                    continue
                if cell["type"] == "uri" and not extra:
                    continue
                if cell["type"] != "literal" or extra not in (set(), {"datatype"}, {"xml:lang"}):
                    return {"status": "invalid_answer"}
                if any(not isinstance(cell[k], str) or not cell[k] for k in extra):
                    return {"status": "invalid_answer"}
        result = {"status": "ok"}
        if has_blanks:
            count = rename_isolated(rows)
            if count is None:
                return {"status": "unsupported_bnode"}
            result["blank_nodes"] = count
            body = json.dumps(document, separators=(",", ":")).encode()
        del rows, document
        result["typed"] = canonical(body, False)
        return result
    except (ValueError, KeyError, TypeError, RecursionError):
        return {"status": "invalid_answer"}


def reference(path, receipt):
    if not path:
        return {}
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique_object)
    if data.get("blank_node_check") != receipt.get("blank_node_check"):
        raise ValueError("reference blank-node protocol differs")
    if data["dataset"] != receipt["dataset"] or data["source_commit"] != receipt["source_commit"]:
        raise ValueError("reference dataset or query revision differs")
    if "expected_triples" in data and data["expected_triples"] != receipt["expected_triples"]:
        raise ValueError("reference graph size differs")
    if receipt["dataset"] == DATASET:
        if data.get("hdt_sha256") != receipt["source_hdt_sha256"]:
            raise ValueError("reference HDT checksum differs")
        ref_variant = data.get("graph_variant", "original-hdt")
        if ref_variant == receipt["graph_variant"]:
            if data.get("mapping_sha256") != receipt["mapping_sha256"]:
                raise ValueError("reference variant mapping differs")
        elif ref_variant != "original-hdt":
            raise ValueError("unknown reference graph variant")
        receipt["reference_variant"] = ref_variant
        receipt["cross_variant"] = ref_variant != receipt["graph_variant"]
    matching = {}
    for key, sha in receipt["query_sha256"].items():
        if key not in data["answers"]:
            continue
        count, value = data["answers"][key]
        if (data["query_sha256"].get(key) != sha or type(count) is not int or count < 0
                or not re.fullmatch("[a-f0-9]{64}", value)):
            raise ValueError(f"invalid reference entry for {key}")
        matching[key] = [count, value]
    receipt["reference_sha256"] = digest(raw)
    return matching


def compare(result, expected):
    if result.get("status") != "ok":
        return "incomplete"
    if expected is None:
        return "unverified"
    return "match" if result["typed"] == expected else "mismatch"


def agreement(left, right):
    if left.get("status") != "ok" or right.get("status") != "ok":
        return "incomplete"
    return "agree" if left["typed"] == right["typed"] else "mismatch"


def coverage(selected, records):
    """Include all frozen IDs in the denominator, even after interruption."""
    counts = {}
    for case in selected:
        for name in ("all", case.category):
            group = counts.setdefault(name, Counter())
            group["selected"] += 1
            for mode, samples in records.items():
                result = samples.get(case.key, {})
                group[f"{mode}.{result.get('status', 'unattempted')}"] += 1
                group[f"{mode}.reference.{result.get('reference', 'unattempted')}"] += 1
            if len(records) == 2:
                verdict = agreement(*(mode.get(case.key, {}) for mode in records.values()))
                group[f"cross_mode.{verdict}"] += 1
    return counts


def run(args):
    selected = cases(args.source, args.suite)
    receipt = manifest(selected, args.suite)
    binaries = {m: getattr(args, m).resolve() for m in ("http", "ids") if getattr(args, m)}
    args.expected_triples = TRIPLES if args.fixture_triples is None else args.fixture_triples
    boot = Path("/proc/sys/kernel/random/boot_id")
    receipt.update(
        **graph(args.fixture_triples is not None),
        expected_triples=args.expected_triples, graph_check="cardinality only",
        manifest_sha256=digest((args.store / "MANIFEST").read_bytes()),
        binaries={k: digest(v.read_bytes()) for k, v in binaries.items()},
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        system=platform.system(), kernel=platform.release(), boot=boot.read_text().strip() if boot.exists() else None,
        rayon_num_threads=os.environ.get("RAYON_NUM_THREADS"), stats=False, cache_mib=args.cache_mb,
        timeout_s=args.timeout, grace_s=args.grace, memory_mib=args.memory_mb,
        max_rows=args.max_rows, max_bytes=args.max_bytes,
    )
    if physical := physical_controls(args):
        receipt["physical"] = physical
    if getattr(args, "anchor", None):
        receipt["crj_anchor"] = args.anchor
    if getattr(args, "crj", None):
        receipt.update(crj=args.crj, dispatch_log=args.dispatch_log)
        if getattr(args, "support", None) or getattr(args, "closed", None):
            receipt.update(crj_support=args.support, crj_closed=args.closed)
        if getattr(args, "bridge", None):
            receipt.update(crj_bridge=args.bridge)
    if getattr(args, "http_drain", False):
        from http_drain import policy
        receipt["http_drain"] = policy()
    if args.blank_node_check:
        receipt["blank_node_check"] = args.blank_node_check
    if args.cgroup:
        receipt["cgroup_v2"] = args.cgroup.controls
    expected = reference(args.reference, receipt)
    args.output.mkdir()
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    records = {m: {} for m in binaries}
    try:
        with capture(args) as after, (args.output / "samples.jsonl").open("x") as out:
            for mode, binary in binaries.items():
                with session(mode, binary, args) as worker:
                    for case in selected:
                        sample, body = worker.ask(case.query)
                        if after is not None:
                            after(case.key)
                        if body is not None:
                            sample.update(check_body(body, case.variables, args.max_rows, sample.get("id_rows"),
                                                     args.blank_node_check))
                            sample["bytes"] = len(body)
                            del body
                        sample.update(case=case.key, mode=mode, reference=compare(sample, expected.get(case.key)))
                        if mode == "ids" and "http" in records:
                            sample["cross_mode"] = agreement(sample, records["http"][case.key])
                        records[mode][case.key] = sample
                        print(json.dumps(sample, separators=(",", ":")), file=out, flush=True)
    finally:
        report = coverage(selected, records)
        (args.output / "coverage.json").write_text(json.dumps(report, indent=2) + "\n")
    totals = report["all"]
    print(json.dumps(totals, sort_keys=True))
    if any(key.endswith(".mismatch") and n for key, n in totals.items()):
        return 1
    if args.require_complete:
        for mode in binaries:
            field = "reference.match" if args.reference else "ok"
            if totals[f"{mode}.{field}"] != len(selected):
                return 2
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    blank_node_option(parser)
    physical_options(parser)
    parser.add_argument("source", type=Path, help="verified WDBench checkout containing Queries/")
    parser.add_argument("store", type=Path, help="immutable build-disk base")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--http", type=Path, help="TripleLight server executable")
    parser.add_argument("--http-drain", action="store_true",
                        help="experimentally discard a bounded oversized tail before reusing an HTTP worker")
    parser.add_argument("--ids", type=Path, help="wdbench-ids executable")
    parser.add_argument("--anchor", choices=ANCHOR_POLICIES,
                        help="opt into reverse-star handoff independently of --crj on a supporting build")
    parser.add_argument("--crj", choices=STRATEGIES, help="opt-in strategy on a CRJ-enabled build")
    parser.add_argument("--bridge", choices=("scalar","bits"), help="test a path between two anchored guards")
    parser.add_argument("--support", choices=("scalar", "bits"), help="propagate seeds through incident path joins")
    parser.add_argument("--closed", choices=("domain", "vertices", "components", "count"), help="prune returning prefixes")
    parser.add_argument("--dispatch-log", action="store_true", help="diagnostic pass only, one mode at a time")
    parser.add_argument("--suite", choices=("gate", "full"), default="gate")
    parser.add_argument("--timeout", type=float, default=60, help="per-query deadline in seconds")
    parser.add_argument("--grace", type=float, default=2, help="extra wall seconds for complete transfer or cancellation")
    parser.add_argument("--startup-timeout", type=float, default=300)
    parser.add_argument("--memory-mb", type=int, default=1024)
    parser.add_argument("--cache-mb", type=int, default=6144)
    parser.add_argument("--cgroup-parent", type=Path, help="delegated Linux cgroup v2 parent")
    parser.add_argument("--cgroup-memory-mb", type=int, help="hard budget in MiB per worker, no swap")
    parser.add_argument("--max-rows", type=int, default=100_000)
    parser.add_argument("--max-bytes", type=int, default=32 << 20)
    parser.add_argument("--reference", type=Path, help="frozen independent typed answer digests")
    parser.add_argument("--require-complete", action="store_true", help="also fail on any incomplete or missing reference case")
    parser.add_argument("--fixture-triples", type=int, help="mark a test run on a small graph of this size")
    args = parser.parse_args(argv)
    if (args.support or args.closed or args.bridge) and args.crj not in ("meeting", "auto"):
        parser.error("--support, --closed and --bridge require --crj meeting or --crj auto")
    if args.http_drain and (not args.http or args.ids):
        parser.error("--http-drain requires HTTP alone")
    if args.http_drain and args.fixture_triples is None and args.cgroup_parent is None:
        parser.error("--http-drain requires a worker cgroup on the corpus")
    if args.dispatch_log and (not args.crj or (args.http and args.ids)):
        parser.error("--dispatch-log needs --crj and one mode")
    if args.crj in ("observe", "observe-order") and not args.dispatch_log:
        parser.error("use --dispatch-log with a CRJ observer")
    if not (args.http or args.ids):
        parser.error("provide --http and/or --ids")
    if not (args.store / "MANIFEST").is_file() or (args.store / "CURRENT").exists():
        parser.error("expected a bare immutable build-disk store")
    if (any(not math.isfinite(x) or x <= 0 for x in (args.timeout, args.startup_timeout))
            or not math.isfinite(args.grace) or args.grace < 0):
        parser.error("use finite positive deadlines and nonnegative grace")
    if min(args.max_bytes, args.max_rows, args.memory_mb, args.cache_mb) < 1:
        parser.error("budgets must be positive")
    if (args.cgroup_parent is None) != (args.cgroup_memory_mb is None):
        parser.error("provide --cgroup-parent and --cgroup-memory-mb together")
    args.cgroup = None
    if args.cgroup_parent is not None:
        try:
            args.cgroup = Budget(args.cgroup_parent, args.cgroup_memory_mb)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
