#!/usr/bin/env python3
"""Freeze independent Apache Jena answers directly over a read-only HDT."""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import time

from prepare import cases, digest, manifest
from run import DATASET, TRIPLES, check_body
from worker import Worker, session

SUBJECTS = 92_498_623
ZENODO_MD5 = "c52900d339bd9fe7a9ee6130577ccd9b"


def identify(path, fixture):
    """Check the published file checksum before starting the reference engine."""
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as source:
        if path.suffix != ".hdt" or source.read(4) != b"$HDT":
            raise ValueError("expected an uncompressed .hdt")
        source.seek(0)
        while data := source.read(1 << 20):
            sha.update(data)
            md5.update(data)
    if not fixture and md5.hexdigest() != ZENODO_MD5:
        raise ValueError("wrong Zenodo HDT checksum")
    return {"hdt_sha256": sha.hexdigest(), "hdt_md5": md5.hexdigest()}


def artifacts(tool):
    files = [*(tool / "classes").glob("*.class"), *(tool / "lib").glob("*.jar")]
    hashes = {str(p.relative_to(tool)): digest(p.read_bytes()) for p in sorted(files)}
    required = {"classes/HdtReference.class", "lib/hdt-jena-3.0.10.jar", "lib/jena-arq-4.3.2.jar"}
    if not required <= hashes.keys():
        raise ValueError("expected compiled HdtReference and pinned runtime dependencies")
    return hashes


def classpath(tool):
    return os.pathsep.join([str(tool / "classes"), str(tool / "lib" / "*")])


class Jena(Worker):
    def pipe_command(self):
        args = self.args
        return [self.binary, "-XX:ActiveProcessorCount=2", "-XX:+ExitOnOutOfMemoryError",
                f"-Xmx{args.heap_mb}m", f"-Djava.io.tmpdir={self.scratch}",
                f"-XX:ErrorFile={self.scratch}/jvm-%p.log", "-cp", classpath(args.tool),
                "HdtReference", args.store, str(math.ceil(args.timeout * 1000)),
                str(args.max_rows), str(args.max_bytes), str(args.expected_subjects)]


def collect(args):
    selected = cases(args.source, args.suite)
    receipt = manifest(selected, args.suite)
    fixture = args.fixture_triples is not None
    args.expected_triples = args.fixture_triples if fixture else TRIPLES
    args.expected_subjects = 0 if fixture else SUBJECTS
    receipt.update(
        dataset="fixture" if fixture else DATASET,
        engine="Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10",
        expected_triples=args.expected_triples, expected_subjects=args.expected_subjects or None,
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        heap_mib=args.heap_mb, max_rows=args.max_rows, max_bytes=args.max_bytes,
        timeout_s=args.timeout, grace_s=args.grace,
        artifacts_sha256=artifacts(args.tool), **identify(args.store, fixture),
    )
    args.output.mkdir()
    statuses = {}
    answers = {}
    try:
        with (args.output / "samples.jsonl").open("x") as out, session("jena", args.java, args, Jena) as worker:
            for case in selected:
                sample, body = worker.ask(case.query)
                if body is not None:
                    sample.update(check_body(body, case.variables, args.max_rows, sample["jena_rows"]))
                    sample["bytes"] = len(body)
                    del body
                sample["case"] = case.key
                statuses[case.key] = sample["status"]
                if sample["status"] == "ok":
                    answers[case.key] = sample["typed"]
                print(json.dumps(sample, separators=(",", ":")), file=out, flush=True)
    finally:
        counts = {}
        for case in selected:
            for group in ("all", case.category):
                counts.setdefault(group, Counter())[statuses.get(case.key, "unattempted")] += 1
        receipt.update(coverage=counts, answers=answers)
        (args.output / "reference.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(counts["all"], sort_keys=True))
    return 2 if args.require_complete and len(answers) != len(selected) else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="verified WDBench checkout containing Queries/")
    parser.add_argument("store", type=Path, help="uncompressed wdbench.hdt")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--tool", required=True, type=Path, help="directory containing classes/ and lib/")
    parser.add_argument("--suite", choices=("gate", "full"), default="gate")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--grace", type=float, default=2)
    parser.add_argument("--startup-timeout", type=float, default=300)
    parser.add_argument("--heap-mb", type=int, default=1536, help="Java heap cap in MiB")
    parser.add_argument("--max-rows", type=int, default=100_000)
    parser.add_argument("--max-bytes", type=int, default=32 << 20)
    parser.add_argument("--fixture-triples", type=int, help="explicitly label and check a small fixture")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)
    args.java = shutil.which("java")
    if not args.java:
        parser.error("Java 17 or newer required")
    if (any(not math.isfinite(x) or x <= 0 for x in (args.timeout, args.startup_timeout))
            or not math.isfinite(args.grace) or args.grace < 0):
        parser.error("use finite positive deadlines and nonnegative grace")
    if min(args.max_rows, args.max_bytes, args.heap_mb) < 1 or max(args.max_rows, args.max_bytes) >= 2**31:
        parser.error("use positive budgets with row and byte limits below 2^31")
    if args.fixture_triples is not None and args.fixture_triples < 1:
        parser.error("expected a nonempty fixture")
    return collect(args)


if __name__ == "__main__":
    sys.exit(main())
