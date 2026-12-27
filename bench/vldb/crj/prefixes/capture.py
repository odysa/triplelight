"""Untimed capture on the frozen ten-query cohort. The directory is private."""

from argparse import Namespace
import json
import os
from pathlib import Path
import sys

from ...wdbench.prepare import cases, digest

REFERENCE = Path(__file__).resolve().parents[3] / "results/crj-reference/independent-v1.json"
MANIFEST = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
LARGE = "c2rpqs/143"
POLICIES = ("paired", "meeting")
BUILDS = {
    "original": "ec899a322e06527b0c5eb5e3514325ed9dff76f0",
    "expanded": "bd217ad62b85dc92fa610fbdcbf88bc68384e6a2",
}


def reference():
    return json.loads(REFERENCE.read_bytes())


def cohort(source, store, build):
    if digest((store / "MANIFEST").read_bytes()) != MANIFEST:
        raise ValueError("wrong store manifest")
    ref = reference()
    selected = {c.key: c for c in cases(source, "full") if c.key in ref["answers"]}
    if {k: digest(c.query) for k, c in selected.items()} != ref["query_sha256"]:
        raise ValueError("query bytes disagree with independent reference")
    return [selected[LARGE]] if build == "expanded" else list(selected.values())


def capture(args):
    # Keep the standalone driver's import path scoped to the capture process.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
    from run import session, check_body

    cases_to_run = cohort(args.source, args.store, args.build)
    os.environ["RAYON_NUM_THREADS"] = "2"
    args.private.mkdir(mode=0o700)
    (args.private / "worker.sha256").write_text(digest(args.binary.read_bytes()) + "\n")
    for arm in POLICIES:
        dispatch = args.private / f"{arm}.dispatch"
        trace = args.private / f"{arm}.trace"
        dispatch.touch(exist_ok=False)
        trace.touch(mode=0o600, exist_ok=False)
        cfg = Namespace(
            timeout=60,
            grace=2,
            startup_timeout=200,
            store=args.store,
            cache_mb=1024,
            memory_mb=1024,
            max_bytes=536870912,
            max_rows=1000000,
            expected_triples=reference()["expected_triples"],
            crj=arm,
            dispatch_path=dispatch,
            trace_path=trace,
        )
        with (
            (args.private / f"{arm}.attempts").open("x") as out,
            dispatch.open() as log,
            session("ids", args.binary, cfg) as worker,
        ):
            for case in cases_to_run:
                sample, body = worker.ask(case.query)
                if body is not None:
                    sample.update(check_body(body, case.variables, cfg.max_rows, sample.get("id_rows")))
                del body
                sample.update(id=case.key, batches=[json.loads(line) for line in log.readlines()])
                print(json.dumps(sample), file=out, flush=True)
