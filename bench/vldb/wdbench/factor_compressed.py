"""Compare OPTIONAL schedules on the same disk graph with an independently forced root source."""

import argparse
import json
from pathlib import Path
import re

from factor_compressed_cases import ARMS, WITH_DEFER, WITH_DIRECT, graph, schedule
from factor_race import SIZES, collect, policy, trace
from factor_scope import require
from run import unique_object

ROOT_FIELDS = ("root_requests", "root_lists", "root_declines", "root_keys")
ROOT_SUFFIX = re.compile(rb" root_requests=([0-9]+) root_lists=([0-9]+) root_declines=([0-9]+) root_keys=([0-9]+)")
LIVE_FIELDS = ("joined", "live", "base_probes")
LIVE_SUFFIX = re.compile(rb" joined=([0-9]+) live=([0-9]+) base_probes=([0-9]+)(?= outcome=accepted)")
DEFER_FIELDS = ("initial_reads", "deferred_misses")
DEFER_SUFFIX = re.compile(rb" initial_reads=([0-9]+) deferred_misses=([0-9]+)(?= outcome=accepted)")
STORAGE = re.compile(r"packed_[a-z_]+(?: [a-z0-9_]+=[a-z0-9_]+)+")


def inspect(raw, mode, planned, decisions):
    """Keep physical accounting apart from the logical plan."""
    extended = ROOT_SUFFIX.findall(raw)
    body = ROOT_SUFFIX.sub(b"", raw)
    direct = mode == "direct" and planned
    live = LIVE_SUFFIX.findall(body) if direct else []
    deferred = DEFER_SUFFIX.findall(body) if mode == "defer" else []
    if mode == "defer":
        logical = trace(DEFER_SUFFIX.sub(b"", body), "follow")
    else:
        logical = trace(LIVE_SUFFIX.sub(b"", body) if direct else body, mode)
    if logical is None:
        return None
    require(len(extended) == int(planned))
    if mode == "defer":
        require(len(deferred) == 1)
        logical.update(zip(DEFER_FIELDS, map(int, deferred[0]), strict=True))
    if direct:
        require(len(live) == 1)
        logical.update(zip(LIVE_FIELDS, map(int, live[0]), strict=True))
    if planned:
        logical.update(zip(ROOT_FIELDS, map(int, extended[0]), strict=True))
    events, choices = telemetry(raw, decisions)
    return dict(logical=logical, storage=events, choices=choices)


def telemetry(raw, decisions):
    """Projection work can outlive an interrupted OPTIONAL plan."""
    events = [line.decode("ascii") for line in raw.splitlines() if line.startswith(b"packed_")]
    require(all(STORAGE.fullmatch(line) for line in events))
    return events, [json.loads(line, object_pairs_hook=unique_object) for line in decisions.splitlines()]


def configure(identity, folder):
    mode, access = identity["route"].split("/")
    flags, _ = policy(dict(identity, route=mode), folder)
    # All processes reserve the same posting pool. Scalar disables the
    # source itself while cursor invokes the planner and forces refusal.
    planned = access != "scalar"
    flags.update(TL_OPTIONAL_ROOTS="packed" if planned else "off",
                 TL_REPR_INTERSECT=access if planned else "cursor",
                 TL_PACKED_TAIL="full", TL_PACKED_SOURCE="all", TL_PACKED_LAYOUT="adaptive")
    ledger = folder / "decisions"
    if identity["traced"]:
        flags.update(TL_PACKED_TRACE="1", TL_REPR_LOG=str(ledger))
        ledger.touch(exist_ok=False)
    offset = 0

    def read(raw):
        nonlocal offset
        data = ledger.read_bytes() if identity["traced"] else b""
        require(offset <= len(data))
        chunk = data[offset:]
        offset = len(data)
        return inspect(raw, mode, planned, chunk)

    return flags, read


def controls(parser):
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--direct", dest="arms", action="store_const", const=WITH_DIRECT,
                         help="Include the matched direct consumer on all four root sources.")
    choices.add_argument("--defer", dest="arms", action="store_const", const=WITH_DEFER,
                         help="Include matched direct and delayed consumers and two extra fixtures.")
    parser.set_defaults(arms=ARMS)


def capture(destination, loader, worker, revision, arms=ARMS):
    panels = ((size, graph(size), schedule(size, arms)) for size in SIZES)
    collect(destination, loader, worker, revision, panels, configure)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("destination", "loader", "worker"):
        parser.add_argument(field, type=Path)
    parser.add_argument("revision")
    controls(parser)
    args = parser.parse_args()
    capture(args.destination, args.loader, args.worker, args.revision, args.arms)
