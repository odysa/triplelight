#!/usr/bin/env python3
"""Reproduce the paths/67 transport diagnostic without changing a full run."""
import argparse
import json
from pathlib import Path

import hdt
from prepare import cases, digest
from reference import Jena, mapping
from run import check_body
from worker import session


class Capture(Jena):
    def pipe_command(self):
        command = super().pipe_command()
        if self.args.stack_mib:
            command.insert(1, f"-Xss{self.args.stack_mib}m")
        # Retain the worker protocol, startup check and original timeouts.
        # The shell only redirects stderr to the fresh private directory.
        return ["/bin/sh", "-c", 'exec 2>"$1"; shift; exec "$@"', "capture",
                self.args.output / "stderr.txt", *command]


def run(args):
    case, = (x for x in cases(args.source, "full") if x.key == "paths/67")
    receipt = hdt.identity(args)
    receipt["index_sha256"] = hdt.verify_index(args.index, receipt["hdt_sha256"])
    args.mapping = mapping(Path(__file__).with_name("variant.json"), receipt)
    receipt.update(case=case.key, query_sha256=digest(case.query), stack_mib=args.stack_mib,
                   max_rows=args.max_rows, max_bytes=args.max_bytes,
                   timeout_s=args.timeout, grace_s=args.grace)
    args.output.mkdir(mode=0o700)
    with session("jena", args.java, args, Capture) as worker:
        worker.start()
        sample, body = worker.ask(case.query)
        if body is not None:
            sample.update(check_body(body, case.variables, args.max_rows, sample["jena_rows"], None))
            sample["bytes"] = len(body)
    error = (args.output / "stderr.txt").read_bytes()
    receipt.update(sample=sample, stderr_sha256=digest(error),
                   overflow=b"java.lang.StackOverflowError" in error,
                   alp_1_frames=error.count(b"org.apache.jena.sparql.path.eval.PathEngineSPARQL.ALP_1("))
    (args.output / "diagnostic.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(sample))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--stack-mib", type=int, choices=(16,))
    parser.set_defaults(timeout=60, grace=2, startup_timeout=300,
                        max_rows=100_000, max_bytes=32 << 20)
    args = parser.parse_args(argv)
    hdt.validate(parser, args)
    if args.fixture_triples is not None or args.heap_mb != 1536:
        parser.error("use the pinned HDT and 1536 MiB heap")
    run(args)


if __name__ == "__main__":
    main()
