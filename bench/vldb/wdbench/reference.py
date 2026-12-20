#!/usr/bin/env python3
"""Freeze independent Apache Jena answers directly over a read-only HDT."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

import hdt
from prepare import cases, manifest
from run import check_body
from worker import Worker, session


class Jena(Worker):
    def pipe_command(self):
        args = self.args
        command = hdt.java_command(args, self.scratch)
        command.extend(["HdtReference", args.store, str(math.ceil(args.timeout * 1000)),
                        str(args.max_rows), str(args.max_bytes), str(args.expected_subjects)])
        if args.index:
            command.append(args.index / "reverse.foq")
        return command


def collect(args):
    selected = cases(args.source, args.suite)
    receipt = manifest(selected, args.suite)
    receipt.update(hdt.identity(args), engine="Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10",
                   max_rows=args.max_rows, max_bytes=args.max_bytes,
                   timeout_s=args.timeout, grace_s=args.grace)
    if args.index:
        receipt["index_sha256"] = hdt.verify_index(args.index, receipt["hdt_sha256"])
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
    hdt.add_arguments(parser)
    parser.add_argument("--index", type=Path, help="verified private FOQ directory built by hdt.py")
    parser.add_argument("--suite", choices=("gate", "full"), default="gate")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--grace", type=float, default=2)
    parser.add_argument("--startup-timeout", type=float, default=300)
    parser.add_argument("--max-rows", type=int, default=100_000)
    parser.add_argument("--max-bytes", type=int, default=32 << 20)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)
    hdt.validate(parser, args)
    if (any(not math.isfinite(x) or x <= 0 for x in (args.timeout, args.startup_timeout))
            or not math.isfinite(args.grace) or args.grace < 0):
        parser.error("use finite positive deadlines and nonnegative grace")
    if min(args.max_rows, args.max_bytes) < 1 or max(args.max_rows, args.max_bytes) >= 2**31:
        parser.error("use positive budgets with row and byte limits below 2^31")
    return collect(args)


if __name__ == "__main__":
    sys.exit(main())
