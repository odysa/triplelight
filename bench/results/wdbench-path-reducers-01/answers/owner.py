"""Optional owner-side direct HDTGraph check. Never writes an augmented follow-up."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import FULL, ORDER, PREFIX, REPO, TRIPLES, decode, history, require


def check_inputs(args, registration, hdt):
    require(hdt.index_digest(args.store) == registration["hdt_sha256"], "HDT identity")
    require(hdt.verify_index(args.index, registration["hdt_sha256"]) == registration["index_sha256"],
            "FOQ identity")
    jars = {key: pin for key, pin in registration["artifacts_sha256"].items() if key.startswith("lib/")}
    artifacts = hdt.artifacts(args.tool)
    require("classes/HdtSpool.class" in artifacts and
            jars == {k: v for k, v in artifacts.items() if k.startswith("lib/")}, "runtime identity")


def check_queries(source, prepare):
    cases = prepare.cases(source, "full")
    manifest = json.dumps(prepare.manifest(cases, "full"), indent=2) + "\n"
    require(hashlib.sha256(manifest.encode()).hexdigest() == FULL, "query manifest")
    return {q.key: q for q in cases}


def attempt(args, case, spool):
    # Use the existing bounded worker and streaming typed verifier. Each session is new.
    with spool.worker.session("jena", args.java, args, spool.Jena) as worker:
        try:
            result = spool.attempt(worker, case)
            if result["status"] == "ok":
                with spool.worker.deadline(15):
                    worker.proc.stdin.close()
                    if worker.proc.stdout.read(1) or worker.proc.wait() != 0:
                        return {"status": "bad_exit"}
            return result
        except (spool.worker.DeadlineExceeded, OSError, RuntimeError, EOFError):
            return {"status": "worker_failure"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="private WDBench checkout")
    parser.add_argument("store", type=Path, help="uncompressed HDT")
    parser.add_argument("index", type=Path, help="FOQ folder with its receipt")
    parser.add_argument("tool", type=Path, help="compiled public WDBench Java tool")
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("--timeout-s", type=int, choices=(1800, 10800), default=1800)
    args = parser.parse_args()
    os.umask(0o077)
    expected = history(args.repo)
    wd = args.repo / "bench/vldb/wdbench"
    sys.path.insert(0, str(wd))
    import hdt
    import prepare
    import reference
    import spool

    args.fixture_triples = None
    args.heap_mb, args.timeout, args.grace, args.startup_timeout = 4096, args.timeout_s, 10, 300
    args.max_rows, args.max_bytes, args.scratch_bytes = 100000, 32 << 20, 256 << 20
    hdt.validate(parser, args)
    registration = decode((args.repo / "bench/results" / PREFIX / "registration.json").read_bytes())
    require(args.expected_triples == TRIPLES and args.expected_subjects == registration["expected_subjects"],
            "different dataset")
    args.mapping = reference.mapping(wd / "variant.json", dict(registration))
    cases = check_queries(args.source, prepare)
    check_inputs(args, registration, hdt)
    outcomes = {}
    gate = True
    for i, key in enumerate(ORDER):
        if not gate:
            outcomes[key] = "unissued"
            continue
        result = attempt(args, cases[key], spool)
        status = result["status"]
        if status == "ok":
            status = "match" if result["typed"] == expected[key] else "mismatch"
        outcomes[key] = status
        if i < 2 and status != "match":
            gate = False
    check_inputs(args, registration, hdt)
    print(json.dumps({"independent_direct_hdtgraph": outcomes}, sort_keys=True))
    return 0 if set(outcomes.values()) == {"match"} else 2


if __name__ == "__main__":
    sys.exit(main())
