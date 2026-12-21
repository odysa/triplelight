#!/usr/bin/env python3
"""Run the fixed admission and duplicate controls with independent probes."""
import argparse
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import time

from check_comparison import layout, require
from donor_pairs import diagnose
from gap_plan import SHAPES, extra
from plan import ITEMS, LIMITS, SOURCE, STORES, TRIPLES, packed
from progress_plan import calls
from progress_trial import catalog, check_answer
from worker import session

REVISION = "eb743e88f172b65951dfb1394de7817aa4034904"
VERSION = "packed-target-v1"
GROUPS = ("20-scattered", "31-reorder", "34-eight", "pairs", "ascending",
          "descending", "primed", "shared")
STRATEGIES = ("adaptive", "progressive", "immediate", "second", "rank")
ARMS = ("cursor", *(arm + suffix for arm in STRATEGIES for suffix in ("", "-dedup")))
MODES = ("ids", "http", "diagnostic")


def options(arm):
    if arm == "cursor":
        return {}
    base = arm.removesuffix("-dedup")
    policy = "adaptive" if base == "adaptive" else "progressive"
    flags = packed(FILTER=policy, MULTI=policy, BORROW="1", SOURCE="all", GAPS="words",
                   DONOR="run", BOUNDARY="partial")
    if base in ("immediate", "second", "rank"):
        flags["TL_PACKED_REUSE"] = base
    if base != arm:
        flags["TL_PACKED_DEDUP"] = "targets"
    return flags


def schedule():
    for group in GROUPS:
        for store in STORES[1:]:
            for arm in ARMS:
                for mode in MODES:
                    yield dict(group=group, store=store, arm=arm, mode=mode)


def sequence(group):
    if group == "shared":
        return [(cycle, q) for cycle in range(3) for q in SHAPES]
    return list(calls(group, 2))


def fixture():
    digest, triples, texts, expected = catalog(ITEMS, True, extra)
    require(digest == SOURCE and triples == TRIPLES, "changed workload")
    return {k: " ".join(v.splitlines()).encode() for k, v in texts.items()}, expected


def launch(release, tag, store, texts, expected, emit):
    mode = tag["mode"]
    args = argparse.Namespace(store=store, expected_triples=TRIPLES, **LIMITS)
    steps = sequence(tag["group"])

    def record(row):
        cycle, q = steps[row["key"]]
        row.update(kind="call", cycle=cycle, query=q, **tag)
        emit(row)
        require(row["status"] == "ok", "unsuccessful call")

    if mode == "diagnostic":
        queries = [texts[q] for _, q in steps]
        cases = [dict(expected=expected[q]) for _, q in steps]
        diagnose(args, release, queries, cases, record)
        return

    binary = release / ("triplelight" if mode == "http" else "wdbench-ids")
    with session(mode, binary, args) as worker:
        worker.start()
        pid = worker.proc.pid
        for i, (_, q) in enumerate(steps):
            result, body = worker.ask(texts[q])
            check_answer(result, body, expected[q])
            record(dict(result, key=i))
            require(worker.proc is not None and worker.proc.pid == pid, "worker restarted")


def run(args, emit):
    os.environ["RAYON_NUM_THREADS"] = "1"
    args.scratch.mkdir()
    if args.ordered:
        stores = {name: args.work / f"synthetic-{codec}" / arm / "db"
                  for name, codec, arm in (("control", "v5", "independent"),
                                           ("shared", "v5", "ordered"),
                                           ("adaptive", "v6", "independent"),
                                           ("combined", "v6", "ordered"))}
    else:
        stores = {name: args.work / str(i) / "db" for i, name in enumerate(STORES) if i}

    def identity():
        return dict(boot_sha256=sha256(layout.boot_id().encode()).hexdigest(),
                    files={name: layout.store_files(path, 4) for name, path in stores.items()},
                    binaries={n: layout.sha256(args.release / n) for n in layout.EXECUTABLES})

    revision = (args.release / "revision").read_text().strip()
    require(revision == REVISION, "wrong source")
    texts, expected = fixture()
    before = identity()
    emit(dict(kind="setup", version=VERSION, revision=REVISION, **before, system=platform.system(),
              host=platform.machine(), kernel=platform.release(), rayon=1, limits=LIMITS,
              timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              arms={k: options(k) for k in ARMS},
              queries={q: sha256(data).hexdigest() for q, data in texts.items()}))
    failures = 0
    for ordinal, tag in enumerate(schedule()):
        if not ordinal % (len(ARMS)*len(MODES)):
            print(ordinal, tag["group"], tag["store"], flush=True)
        with layout.controls("off", "off", args.scratch, options(tag["arm"])):
            try:
                launch(args.release, tag, stores[tag["store"]], texts, expected, emit)
            except Exception as exc:
                failures += 1
                emit(dict(kind="failure", **tag, exception=type(exc).__name__))
    require(identity() == before, "store, binary or boot changed")
    require(not failures, "worker failure")
    emit(dict(kind="complete"))


def trial(args):
    with args.output.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as log:
        def emit(row):
            log.write((json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode())
            if row.get("kind") == "failure" or row.get("key") == 0:
                log.flush()
        try:
            run(args, emit)
        except BaseException as error:
            emit(dict(kind="error", exception=type(error).__name__))
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "work", "scratch", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--ordered", action="store_true", help="read ordered output study stores")
    trial(parser.parse_args())
