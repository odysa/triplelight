#!/usr/bin/env python3
"""All unordered COUNT pairs, including repeats, over keys with usable donor panels."""
import argparse
import gzip
from hashlib import sha256
from itertools import combinations_with_replacement
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit

from donor_oracle import ID, describe, digest, inventory, require
from donor_prefixes import CACHE, POLICIES, add_boundaries, boot_id, config, ranked, reader
from fixture import fingerprint, literal
import layout_trials as layout
from plan import LIMITS
from progress_trial import check_answer
from run_queries import server
from worker import deadline, post, session

VERSION = "packed-donor-pairs-v3"
BOUNDARIES = "packed-donor-pairs-v4"
CERTIFICATES = "packed-donor-pairs-v5"
STREAM = {"A-cursor": ("A", {}), "AS-cursor": ("AS", {}),
          **{name: (store, config("stream", name)) for name, (store, _) in POLICIES.items()}}
ARMS = {**STREAM, **{
    name.replace(store, store + "-reuse", 1):
        (store, dict(config("stream", name), TL_PACKED_TAIL="reuse"))
    for name, (store, _) in POLICIES.items()}}


def schedule(arms=ARMS):
    order = tuple(arms)
    for turn in (0, 1):
        for mode in (("ids", "http") if turn == 0 else ("http", "ids")):
            for arm in order if turn == 0 else order[::-1]:
                yield "worker", mode, arm, turn
    for arm in arms:
        yield "diagnostic", "http", arm, 0


def tasks(root, stores):
    # The data-dependent population deliberately includes every directly
    # projectable key. No query spelling, key ID or RDF term enters a receipt.
    ids, ref = describe(stores["A"], stores["AS"])
    keys = [k for k, case in zip(ids, ref["cases"], strict=True) if case["predicted"]["shared_frames"]]
    return pair_tasks(root, stores, ids, keys, ref)


def pair_tasks(root, stores, ids, keys, ref):
    require(2 <= len(keys) <= 64, "this pair study requires 2 to 64 projectable keys")
    with reader(root / "packed-donors", stores["A"], ref["triples"], {}) as ask:
        terms = [ask("terms", k) for k in keys]
    require(len(set(terms)) == len(keys) and all("\n" not in t and "\r" not in t for t in terms),
            "keys missing or unsuitable for single-line transport")
    sets = [{s for s, in ID.iter_unpack(ids[k])} for k in keys]
    requests, oracle = [], []
    for a, b in combinations_with_replacement(range(len(keys)), 2):
        query = f"SELECT (COUNT(*) AS ?n) WHERE {{ ?s {terms[a]} . ?s {terms[b]} }}".encode()
        count = len(sets[a] & sets[b])
        oracle.append(dict(left=a, right=b, matches=count, query_sha256=sha256(query).hexdigest(),
                           expected=fingerprint(["n"], [[literal(count)]])))
        requests.append(query)
    return requests, dict(cases=oracle, triples=ref["triples"], files=ref["files"],
                          pos_rows_sha256=ref["pos_rows_sha256"], degrees=list(map(len, sets)))


def execute(args, release, mode, queries, cases, emit):
    binary = release / ("triplelight" if mode == "http" else "wdbench-ids")
    with session(mode, binary, args) as client:
        start = time.perf_counter_ns()
        client.start()
        startup = time.perf_counter_ns() - start
        for cycle in (0, 1):
            for i, query in enumerate(queries):
                row, body = client.ask(query)
                check_answer(row, body, cases[i]["expected"])
                emit(dict(row, key=i, cycle=cycle, startup_ns=startup))
                require(client.proc is not None, "worker stopped")


def diagnose(args, release, queries, cases, emit):
    os.environ.update(TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TL_PACKED_TRACE="1",
                      TRIPLELIGHT_HOST="127.0.0.1")
    limit = args.timeout + args.grace
    with tempfile.TemporaryFile() as log, server(
            release / "triplelight", args.store, False, plan_log=log, cache_mib=CACHE,
            query_memory_mib=args.memory_mb) as (url, _):
        port = urlsplit(url).port
        with deadline(limit):
            ready, body = post(port, b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }", 4096, limit)
            require(ready["status"] == "ok" and
                    int(json.loads(body)["results"]["bindings"][0]["n"]["value"]) == args.expected_triples,
                    "wrong diagnostic store")
        for i, query in enumerate(queries):
            start = os.fstat(log.fileno()).st_size
            with deadline(limit):
                row, body = post(port, query, args.max_bytes, limit)
            end = os.fstat(log.fileno()).st_size
            raw = os.pread(log.fileno(), end - start, start).decode().splitlines()
            check_answer(row, body, cases[i]["expected"])
            emit(dict(key=i, cycle=0, status=row["status"], typed=row.get("typed"),
                      cache=[s for s in raw if s.startswith("block_cache ")],
                      events=[s for s in raw if s.startswith(("packed_", "block_cache osp "))]))


def run(root, stores, scratch, emit, boundaries=False, certificates=False):
    arms = add_boundaries(ARMS) if boundaries else ARMS
    if certificates:
        arms = ranked(ARMS)
    queries, ref = tasks(root, stores)
    version = CERTIFICATES if certificates else BOUNDARIES if boundaries else VERSION
    measure(root, stores, scratch, emit, arms, version, queries, ref)


def measure(root, stores, scratch, emit, arms, version, queries, ref):
    def binaries():
        return {exe: digest(root / exe) for exe in ("packed-donors", "wdbench-ids", "triplelight")}

    boot, files = boot_id(), binaries()
    emit(dict(kind="setup", version=version,
              revision=(root / "revision").read_text().strip(), boot=boot, binaries=files,
              rayon_threads=1, arms=arms, limits=LIMITS, **ref))
    args = argparse.Namespace(**LIMITS, expected_triples=ref["triples"])
    failures = 0
    for kind, mode, arm, turn in schedule(arms):
        require(boot_id() == boot and binaries() == files, "system changed")
        print(kind, mode, arm, turn, len(queries), flush=True)
        label = dict(kind=kind, mode=mode, arm=arm, turn=turn)

        def record(row):
            nonlocal failures
            failures += row["status"] != "ok"
            emit(dict(label, **row))

        store, flags = arms[arm]
        args.store = stores[store]
        try:
            with layout.controls("off", "off", scratch, dict(flags, RAYON_NUM_THREADS="1")):
                if kind == "worker":
                    execute(args, root, mode, queries, ref["cases"], record)
                else:
                    diagnose(args, root, queries, ref["cases"], record)
        except Exception as exc:
            record(dict(status=type(exc).__name__))
    require(boot_id() == boot and binaries() == files, "system changed")
    require({k: inventory(v) for k, v in stores.items()} == ref["files"], "store changed")
    emit(dict(kind="complete", failures=failures))
    require(failures == 0, "failed pair requests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("release", "A", "AS", "output"):
        parser.add_argument(field, type=Path)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--boundaries", action="store_true")
    variants.add_argument("--certificates", action="store_true")
    args = parser.parse_args()
    with gzip.open(args.output, "xt", compresslevel=3) as output, tempfile.TemporaryDirectory() as scratch:
        run(args.release, {"A": args.A, "AS": args.AS}, Path(scratch),
            lambda row: print(json.dumps(row, separators=(",", ":")), file=output),
            args.boundaries, args.certificates)
