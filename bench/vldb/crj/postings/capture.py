"""Optional private remeasurement of the frozen cohort on an opt-in worker."""
import argparse
import json
import os
from pathlib import Path
import sys

from ..prefixes.capture import cohort, reference
from ...wdbench.prepare import cases as corpus, digest
from .dispatch import BALANCED, POLICIES, WEIGHTED, add_modes


def capture(args, modes, *, ordered=False, memory_mb=1024, selected=None):
    # The worker's helpers use script-relative imports.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
    from run import check_body, session

    cases = cohort(args.source, args.store, "original")
    if selected is not None:
        pool = {c.key: c for c in corpus(args.source, "full")}
        cases = [pool[k] for k in selected]
    args.private.mkdir(mode=0o700)
    for mode in modes:
        log = args.private / (mode + ".dispatch")
        cfg = argparse.Namespace(store=args.store, crj=mode, dispatch_path=log,
                                 timeout=60, grace=2, startup_timeout=200, cache_mb=1024, memory_mb=memory_mb,
                                 max_bytes=536870912, max_rows=1_000_000,
                                 expected_triples=reference()["expected_triples"])
        log.touch(exist_ok=False)
        output = args.private / f"probe-{mode}.jsonl"
        with output.open("x") as sink, log.open() as dispatch, session("ids", args.binary, cfg) as worker:
            for case in cases:
                sample, body = worker.ask(case.query)
                if body is not None:
                    if ordered:
                        sample["ordered_raw"] = digest(body)
                    sample.update(check_body(body, case.variables, cfg.max_rows, sample.get("id_rows")))
                del body
                sample.update(id=case.key, batches=[json.loads(line) for line in dispatch.readlines()])
                print(json.dumps(sample), file=sink, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "store", "binary", "private"):
        parser.add_argument(name, type=Path)
    add_modes(parser)
    args = parser.parse_args()
    os.umask(0o077)
    os.environ["RAYON_NUM_THREADS"] = "2"
    capture(args, BALANCED if args.balanced else WEIGHTED if args.weighted else POLICIES)


if __name__ == "__main__":
    main()
