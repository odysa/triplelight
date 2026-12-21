#!/usr/bin/env python3
"""Replay every POS key touched by a donor using serial Rust counters and exact ID checks."""
import argparse
from contextlib import contextmanager
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from donor_oracle import describe, digest, inventory, require
from gap_plan import KERNELS
from storage import boot_id
from worker import deadline

VERSION = "packed-donor-prefixes-v1"
BOUNDARIES = "packed-donor-boundaries-v1"
CERTIFICATES = "packed-donor-ranks-v1"
CACHE = 6144
POLICIES = {"A": ("A", {}), "AS": ("AS", {}),
            "AS-carry": ("AS", {"TL_PACKED_DONOR": "carry"}),
            "AS-run": ("AS", {"TL_PACKED_DONOR": "run"})}
FIELDS = "execution_ns rows bytes polls pos_calls pos_bytes osp_calls osp_bytes all_calls all_bytes".split()


def add_boundaries(arms):
    return {**arms, **{key + "-edge": (store, dict(flags, TL_PACKED_BOUNDARY="partial"))
                       for key, (store, flags) in arms.items() if not key.endswith("-cursor")}}


def ranked(arms):
    """Serial 2×2×2 shared controls, plus local and cursor baselines."""
    base = add_boundaries({name: pair for name, pair in arms.items() if "-carry" not in name})
    return {**base, **{name + "-rank": (store, dict(flags, TL_PACKED_CERTIFICATE="ends"))
                       for name, (store, flags) in base.items()
                       if store == "AS" and not name.endswith("-cursor")}}


def sessions(policies=POLICIES):
    for mode in ("cursor", "count", "stream"):
        for name in policies:
            if mode == "cursor" and name not in ("A", "AS"):
                continue
            yield mode, name


def config(mode, name, arms=None):
    if arms is None:
        arms = ranked(POLICIES) if name.endswith("-rank") else add_boundaries(POLICIES)
    return {} if mode == "cursor" else dict(KERNELS["words"], **arms[name][1])


def environment(flags):
    return dict(PATH=os.environ["PATH"], RAYON_NUM_THREADS="1",
                TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TL_PACKED_TRACE="1", **flags)


@contextmanager
def reader(binary, store, triples, flags):
    """Capture traces from the same serial request, outside both clocks."""
    with tempfile.TemporaryFile() as log, subprocess.Popen(
            [binary, store, str(CACHE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=log, env=environment(flags)) as proc:
        try:
            with deadline(60):
                require(proc.stdout.readline() == f"ready {triples}\n".encode(), "wrong worker")
            def request(mode, key):
                offset = os.fstat(log.fileno()).st_size
                line = f"{mode} {key[0]} {key[1]}\n".encode()
                with deadline(30):
                    start = time.monotonic_ns()
                    proc.stdin.write(line)
                    proc.stdin.flush()
                    header = proc.stdout.readline().split()
                    if mode == "terms":
                        require(len(header) == 2 and header[0] == b"terms", "missing term spellings")
                        return proc.stdout.read(int(header[1])).decode()
                    require(len(header) == len(FIELDS)+1, "bad probe header")
                    record = dict(zip(FIELDS, map(int, header[1:]), strict=True))
                    require(0 <= record["bytes"] <= 8 << 20, "response too large")
                    body = proc.stdout.read(record["bytes"])
                    elapsed = time.monotonic_ns() - start
                size = os.fstat(log.fileno()).st_size - offset
                trace = os.pread(log.fileno(), size, offset).decode().splitlines()
                events = [s for s in trace if s.startswith("packed_")]
                require(len(body) == record["bytes"], "short ID response")
                return dict(record, status=header[0].decode(), wall_ns=elapsed, events=events,
                            body_sha256=sha256(body).hexdigest()), body

            yield request
            proc.stdin.close()
            require(proc.wait(timeout=10) == 0 and proc.stdout.read() == b"", "unclean worker")
        finally:
            if proc.poll() is None:
                proc.kill()


def run(release, stores, emit, boundaries=False, certificates=False):
    policies = add_boundaries(POLICIES) if boundaries else POLICIES
    if certificates:
        policies = ranked(POLICIES)
    answers, reference = describe(stores["A"], stores["AS"], boundaries=boundaries or certificates,
                                  certificates=certificates)
    version = CERTIFICATES if certificates else BOUNDARIES if boundaries else VERSION
    measure(release, stores, emit, policies, version, answers, reference)


def measure(release, stores, emit, policies, version, answers, reference):
    exe = release / "packed-donors"
    binary, boot = digest(exe), boot_id()
    emit(dict(kind="setup", version=version,
              cache_mb=CACHE, binary_sha256=binary,
              revision=(release / "revision").read_text().strip(), boot=boot,
              controls={f"{m}/{n}": config(m, n, policies) for m, n in sessions(policies)}, **reference))
    failures = 0
    for mode, arm in sessions(policies):
        require(boot_id() == boot and digest(exe) == binary, "host or reader changed")
        print(mode, arm, len(answers), flush=True)
        flags = config(mode, arm, policies)
        with reader(exe, stores[policies[arm][0]], reference["triples"], flags) as query:
            for cycle in (0, 1):
                for i, (key, expected) in enumerate(answers.items()):
                    tag = dict(kind="probe", mode=mode, arm=arm, cycle=cycle, key=i)
                    try:
                        row, body = query(mode, key)
                    except Exception as error:
                        emit(dict(tag, status=type(error).__name__))
                        raise
                    if row["status"] == "ok" and (row["rows"]*8 != len(expected) or
                            body != (b"" if mode == "count" else expected)):
                        row["status"] = "mismatch"
                    failures += row["status"] != "ok"
                    emit(dict(tag, **row))
    require({k: inventory(v) for k, v in stores.items()} == reference["files"], "store changed")
    require(boot_id() == boot and digest(exe) == binary, "host or reader changed")
    emit(dict(kind="complete", failures=failures))
    require(failures == 0, "one or more probes failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("release", "A", "AS", "output"):
        parser.add_argument(field, type=Path)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--boundaries", action="store_true")
    variants.add_argument("--certificates", action="store_true")
    args = parser.parse_args()
    with gzip.open(args.output, "xt", compresslevel=3) as output:
        run(args.release, {"A": args.A, "AS": args.AS},
            lambda row: print(json.dumps(row, separators=(",", ":")), file=output),
            args.boundaries, args.certificates)
