#!/usr/bin/env python3
"""Freeze independent Apache Jena answers directly over a read-only HDT."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

import hdt
from prepare import cases, digest, manifest
from run import blank_node_option, check_body, unique_object
from worker import Worker, session


VARIANT_SHA256 = "27ca309319c4a0b099924f1a90e5c41442b5a8a3472235718bd34eac270f443f"


def mapping(path, receipt):
    raw = path.read_bytes()
    checksum = digest(raw)
    if receipt["dataset"] != "fixture" and checksum != VARIANT_SHA256:
        raise ValueError("expected the pinned derived-55-v1 mapping")
    plan = json.loads(raw, object_pairs_hook=unique_object)
    if any(plan[k] != receipt[k] for k in ("dataset", "hdt_sha256", "expected_triples")):
        raise ValueError("mapping belongs to a different graph")
    language, iri = plan["language"], plan["iri"]
    ids = [language["object_id"], *iri["object_ids"]]
    if len(ids) != 55 or any(type(i) is not int or i < 1 for i in ids) or len(set(ids)) != 55:
        raise ValueError("expected 55 distinct object IDs")
    receipt.update(graph_variant=plan["variant"], mapping_sha256=checksum)
    return [str(ids[0]), language["from"], language["to"], iri["prefix"], *map(str, ids[1:])]


class Jena(Worker):
    def pipe_command(self):
        args = self.args
        command = hdt.java_command(args, self.scratch)
        driver = "HdtVariant" if args.mapping else "HdtReference"
        command.extend([driver, args.store, str(math.ceil(args.timeout * 1000)),
                        str(args.max_rows), str(args.max_bytes), str(args.expected_subjects)])
        if args.index:
            command.append(args.index / "reverse.foq")
            command.extend(args.mapping)
        return command


def collect(args):
    selected = cases(args.source, args.suite)
    receipt = manifest(selected, args.suite)
    receipt.update(hdt.identity(args), engine="Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10",
                   max_rows=args.max_rows, max_bytes=args.max_bytes,
                   timeout_s=args.timeout, grace_s=args.grace)
    if args.variant and "classes/HdtVariant.class" not in receipt["artifacts_sha256"]:
        raise ValueError("rebuild the Java tool with HdtVariant")
    if args.index:
        receipt["index_sha256"] = hdt.verify_index(args.index, receipt["hdt_sha256"])
    args.mapping = mapping(args.variant, receipt) if args.variant else []
    if args.blank_node_check:
        receipt["blank_node_check"] = args.blank_node_check
    args.output.mkdir()
    statuses = {}
    answers = {}
    try:
        with (args.output / "samples.jsonl").open("x") as out, session("jena", args.java, args, Jena) as worker:
            if args.mapping:
                # The derived driver verifies both directions before sending ready.
                worker.start()
                receipt.update(mapped_terms=55, mapped_triples=56)
            for case in selected:
                sample, body = worker.ask(case.query)
                if body is not None:
                    sample.update(check_body(body, case.variables, args.max_rows, sample["jena_rows"],
                                             args.blank_node_check))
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
    blank_node_option(parser)
    parser.add_argument("source", type=Path, help="verified WDBench checkout containing Queries/")
    hdt.add_arguments(parser)
    parser.add_argument("--index", type=Path, help="verified private FOQ directory built by hdt.py")
    parser.add_argument("--variant", type=Path, help="query derived-55-v1 using the pinned variant.json")
    parser.add_argument("--suite", choices=("gate", "full"), default="gate")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--grace", type=float, default=2)
    parser.add_argument("--startup-timeout", type=float, default=300)
    parser.add_argument("--max-rows", type=int, default=100_000)
    parser.add_argument("--max-bytes", type=int, default=32 << 20)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)
    hdt.validate(parser, args)
    if args.variant and not args.index:
        parser.error("--variant requires an explicit --index for reverse checks")
    if (any(not math.isfinite(x) or x <= 0 for x in (args.timeout, args.startup_timeout))
            or not math.isfinite(args.grace) or args.grace < 0):
        parser.error("use finite positive deadlines and nonnegative grace")
    if min(args.max_rows, args.max_bytes) < 1 or max(args.max_rows, args.max_bytes) >= 2**31:
        parser.error("use positive budgets with row and byte limits below 2^31")
    return collect(args)


if __name__ == "__main__":
    sys.exit(main())
