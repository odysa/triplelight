#!/usr/bin/env python3
"""Verify larger complete WDBench responses on the derived graph, separately from timed coverage."""
import argparse
from collections import Counter
import hashlib
import http.client
import json
import math
from pathlib import Path
import re
import sys
import zlib

import framed
import hdt
from prepare import cases, digest, manifest
import reference
import run
import worker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify_select as verifier


class Jena(worker.Worker):
    def pipe_command(self):
        a = self.args
        return [*hdt.java_command(a, self.scratch), "HdtSpool", a.store, str(math.ceil(a.timeout * 1000)),
                str(a.max_rows), str(a.max_bytes), str(a.expected_subjects), a.index / "reverse.foq", *a.mapping]


class Export(worker.Worker):
    def pipe_command(self):
        return [*super().pipe_command(), Path(self.scratch) / "answer.json"]


CAPTURE_ERRORS = (worker.PIPE_STATUSES - {"ok"}) | {"io_error"}


def capture_file(process, query):
    process.stdin.write(query + b"\n")
    process.stdin.flush()
    line = process.stdout.readline(128).decode("ascii")
    if line.endswith("\n") and line[:-1] in CAPTURE_ERRORS:
        raise verifier.Rejected(line[:-1])
    match = re.fullmatch(r"ok ([0-9]+) ([0-9]+) ([a-f0-9]{64})\n", line)
    if not match:
        raise EOFError
    rows, size, sha = match.groups()
    return int(rows), int(size), sha


def capture_http(current, query, path):
    conn = http.client.HTTPConnection("127.0.0.1", current.port, timeout=current.wall_limit)
    try:
        headers = {"Accept": "application/sparql-results+json",
                   "Content-Type": "application/sparql-query", "Connection": "close"}
        conn.request("POST", "/sparql", query, headers)
        with conn.getresponse() as response:
            if response.status != 200:
                error = framed.read(response, 4096)
                raise verifier.Rejected(worker.http_status(response.status, error))
            sha = hashlib.sha256()
            total = 0
            with path.open("xb") as out:
                for part in framed.blocks(response, current.args.max_bytes):
                    sha.update(part)
                    total += len(part)
                    if out.write(part) != len(part):
                        raise OSError
            if response.headers.get_content_type() != "application/sparql-results+json":
                raise verifier.Rejected("invalid_answer")
            return None, total, sha.hexdigest()
    finally:
        conn.close()


def check(path, frame, variables, args):
    rows, size, sha = frame
    try:
        with path.open("rb") as stream:
            result = verifier.verify(stream, expected_names=variables, max_rows=args.max_rows,
                                     max_bytes=args.max_bytes, scratch_bytes=args.scratch_bytes)
    except (ValueError, RecursionError):
        return {"status": "invalid_answer"}
    except (OSError, EOFError, zlib.error):
        return {"status": "io_error"}
    if (size, sha) != (result["bytes"], result["wire_sha256"]):
        return {"status": "transport_error"}
    if rows is not None and rows != result["typed"][0]:
        return {"status": "invalid_answer"}
    return dict(status="ok", **result)


def attempt(current, case):
    if current.proc is None:
        current.start()
    path = Path(current.scratch) / "answer.json"
    try:
        with worker.deadline(current.wall_limit):
            if current.mode == "http":
                frame = capture_http(current, case.query, path)
            else:
                frame = capture_file(current.proc, case.query)
        return check(path, frame, case.variables, current.args)
    except (worker.DeadlineExceeded, TimeoutError):
        return {"status": current.stop("client_timeout")}
    except framed.Oversized:
        return {"status": current.stop("oversized_bytes")}
    except (ValueError, OSError, EOFError, http.client.HTTPException):
        return {"status": current.stop("transport_error")}
    except verifier.Rejected as exc:
        return {"status": str(exc)}
    finally:
        path.unlink(missing_ok=True)


def capped(root, receipt):
    """Bind a complete primary run to the pinned suite before selecting any IDs."""
    java = (root / "reference.json").is_file()
    raw = (root / ("reference.json" if java else "receipt.json")).read_bytes()
    data = json.loads(raw, object_pairs_hook=run.unique_object)
    keys = ["source_commit", "source_sha256", "suite", "query_sha256", "dataset", "expected_triples"]
    if java or receipt["dataset"] != "fixture":
        keys.extend(["graph_variant", "mapping_sha256"])
        if data.get("hdt_sha256" if java else "source_hdt_sha256") != receipt["hdt_sha256"]:
            raise ValueError("different source HDT")
    if not java:
        keys.append("manifest_sha256")
    if data.get("blank_node_check") or "protocol" in data or any(data.get(k) != receipt[k] for k in keys):
        raise ValueError("expected the same graph and primary suite")
    modes = ["jena"] if java else list(data["binaries"])
    if not java and (not modes or not set(modes) <= {"ids", "http"}):
        raise ValueError("expected primary candidate modes")
    selected = set()
    sha = hashlib.sha256()
    with (root / "samples.jsonl").open("rb") as samples:
        for mode in modes:
            for key in receipt["query_sha256"]:
                line = samples.readline(64 << 10)
                if not line.endswith(b"\n"):
                    raise ValueError("incomplete primary sample")
                sha.update(line)
                entry = json.loads(line, object_pairs_hook=run.unique_object)
                if entry.get("case") != key or entry.get("mode", "jena") != mode or not entry.get("status"):
                    raise ValueError("missing or out-of-order primary sample")
                if entry["status"] in ("oversized_bytes", "oversized_rows"):
                    selected.add(key)
        if samples.read(1):
            raise ValueError("unexpected extra primary sample")
    receipt.setdefault("capped_from", []).append(dict(modes=modes, receipt_sha256=digest(raw),
                                                       samples_sha256=sha.hexdigest(), cases=len(selected)))
    return selected


def collect(args):
    selected = cases(args.source, args.suite)
    mode, driver = ("http", worker.Worker) if args.http else ("ids_export", Export)
    binary = (args.http or args.ids_export).resolve()
    receipt = manifest(selected, args.suite)
    receipt[f"{mode}_sha256"] = hdt.index_digest(binary)
    receipt.update(hdt.identity(args), protocol="wdbench-spool-v1", max_rows=args.max_rows,
                   max_bytes=args.max_bytes, scratch_bytes=args.scratch_bytes, timeout_s=args.timeout,
                   grace_s=args.grace, startup_timeout_s=args.startup_timeout,
                   memory_mib=args.memory_mb, cache_mib=args.cache_mb,
                   graph_check="candidate cardinality and manifest", candidate_mode=mode,
                   manifest_sha256=digest((args.base / "MANIFEST").read_bytes()))
    if "classes/HdtSpool.class" not in receipt["artifacts_sha256"]:
        raise ValueError("rebuild the Java tool with HdtSpool")
    receipt["index_sha256"] = hdt.verify_index(args.index, receipt["hdt_sha256"])
    args.mapping = reference.mapping(args.variant, receipt)
    if args.capped_from:
        chosen = set().union(*(capped(root, receipt) for root in args.capped_from))
        if not chosen:
            raise ValueError("no capped cases")
        selected = [case for case in selected if case.key in chosen]
    receipt["selected"] = [case.key for case in selected]
    args.output.mkdir()
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    answers = {"jena": {}, mode: {}}
    candidate = argparse.Namespace(**vars(args))
    candidate.store = args.base
    arms = [("jena", args.java, args, Jena), (mode, binary, candidate, driver)]
    try:
        with (args.output / "samples.jsonl").open("x") as out:
            for arm in arms:
                with worker.session(*arm) as current:
                    for case in selected:
                        sample = attempt(current, case)
                        sample.update(case=case.key, mode=current.mode, start=current.starts)
                        answers[current.mode][case.key] = sample
                        print(json.dumps(sample, separators=(",", ":")), file=out, flush=True)
    finally:
        report = Counter(selected=len(selected))
        pairs = {}
        for case in selected:
            for mode, results in answers.items():
                report[f"{mode}.{results.get(case.key, {}).get('status', 'unattempted')}"] += 1
            verdict = run.agreement(*(results.get(case.key, {}) for results in answers.values()))
            pairs[case.key] = verdict
            report[f"pair.{verdict}"] += 1
        coverage = dict(all=report, cases=pairs)
        (args.output / "coverage.json").write_text(json.dumps(coverage, indent=2) + "\n")
    print(json.dumps(report, sort_keys=True))
    if report["pair.mismatch"]:
        return 1
    return 2 if args.require_complete and report["pair.incomplete"] else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="pinned query checkout")
    parser.add_argument("base", type=Path, help="immutable TripleLight build-disk base")
    hdt.add_arguments(parser)
    candidate = parser.add_mutually_exclusive_group(required=True)
    candidate.add_argument("--http", type=Path)
    candidate.add_argument("--ids-export", type=Path, help="untimed wdbench-export binary")
    parser.add_argument("--index", type=Path, required=True, help="private FOQ directory")
    parser.add_argument("--variant", type=Path, default=Path(__file__).with_name("variant.json"))
    parser.add_argument("--suite", choices=("gate", "full"), default="gate")
    parser.add_argument("--capped-from", type=Path, action="append", help="primary output directory, repeat for union")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--grace", type=float, default=2)
    parser.add_argument("--startup-timeout", type=float, default=300)
    parser.add_argument("--cache-mb", type=verifier.positive, default=6144)
    parser.add_argument("--memory-mb", type=verifier.positive, default=1024)
    parser.add_argument("--max-rows", type=verifier.positive, default=verifier.DEFAULT_ROWS)
    parser.add_argument("--max-bytes", type=verifier.positive, default=verifier.DEFAULT_BYTES)
    parser.add_argument("--scratch-bytes", type=verifier.positive, default=verifier.DEFAULT_SCRATCH)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)
    hdt.validate(parser, args)
    if not (args.base / "MANIFEST").is_file() or (args.base / "CURRENT").exists():
        parser.error("expected an immutable build-disk base")
    if args.max_rows >= 2**31:
        parser.error("Jena requires a row cap below 2^31")
    if (any(not math.isfinite(x) or x <= 0 for x in (args.timeout, args.startup_timeout))
            or not math.isfinite(args.grace) or args.grace < 0):
        parser.error("use finite positive deadlines and nonnegative grace")
    return collect(args)


if __name__ == "__main__":
    sys.exit(main())
