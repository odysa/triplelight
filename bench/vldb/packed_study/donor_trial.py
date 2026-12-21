#!/usr/bin/env python3
"""Measure the per-fold OSP subject-lane carry and replay physical read counters."""
import argparse
from functools import partial
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

import donor_plan
from compare import compare
from gap_trial import diagnostic
from plan import LIMITS, TRIPLES
from progress_trial import check_answer
from layout_trials import require
from run_queries import server
from worker import deadline, post


def replay(args, release, query, arm, texts, answers, emit, *, all_slots=False):
    # First the normal embedded diagnostics, then a fresh, serial HTTP
    # process. Block counters turn off JSON streaming and never run in
    # the timed sessions. Capture the OSP read delta after each request.
    diagnostic(args, release, query, arm, texts, answers, emit)
    os.environ.update(TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TRIPLELIGHT_HOST="127.0.0.1")
    with tempfile.TemporaryFile() as log, server(
        release / "triplelight", args.store, False, plan_log=log, cache_mib=args.cache_mb,
        query_memory_mib=args.memory_mb
    ) as (url, _):
        port = urlsplit(url).port
        limit = args.timeout + args.grace
        with deadline(limit):
            row, body = post(port, b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }", 4096, limit)
            require(row["status"] == "ok"
                    and int(json.loads(body)["results"]["bindings"][0]["n"]["value"]) == TRIPLES,
                    "wrong graph on physical replay")
        start = os.fstat(log.fileno()).st_size
        for cycle in (0, 1):
            with deadline(limit):
                row, body = post(port, texts[query].encode(), args.max_bytes, limit)
            check_answer(row, body, answers[query])
            end = os.fstat(log.fileno()).st_size
            raw = os.pread(log.fileno(), end - start, start).decode().splitlines()
            start = end
            events = [s for s in raw if s.startswith(("packed_", "block_cache osp "))]
            cache = dict(cache=[s for s in raw if s.startswith("block_cache ")]) if all_slots else {}
            emit(dict(kind="physical", group=query, arm=arm, cycle=cycle, query=query,
                      events=events, status=row["status"], typed=row.get("typed"), **cache))
            require(row["status"] == "ok", "physical diagnostic failed")


def main(protocol=donor_plan):
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("main", "candidate", "work", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("main_sha")
    parser.add_argument("candidate_sha")
    parser.add_argument("--no-evict", action="store_false", dest="evict", help="uncontrolled OS pages")
    parser.set_defaults(**LIMITS)
    compare(parser.parse_args(), protocol,
            partial(replay, all_slots=getattr(protocol, "ALL_SLOTS", False)))


if __name__ == "__main__":
    main()
