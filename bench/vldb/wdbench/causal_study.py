"""Collect registered one-slot policies in event order. Controllers see no lookahead."""
import argparse
from itertools import product
from pathlib import Path

from audit_pack import require
from causal import Controller, Demand, IDLE, Policy, Step
from paired_geometry import capture, sparse
from paired_scope import pinned
from placement_replay import FILE, read, replay
from placement_study import instances
from prepare import digest
from source_cache import emit
from source_fences import MASK_HEADER
from source_screen import signature


PROTOCOL = "3f3694289aa9d36fc9889379f2991fe0317feb65"
SOURCE = "d9f45c2f1f5c1fd934cb31f4c98d107c0ffe8fa23a8d5e84f1af04a16909474b"
GRID = tuple(k << 10 for k in (4, 8, 16, 32, 64, 128))
POLICIES = tuple(Policy(*values) for values in product(
    GRID, ("whole", "edge"), ("last", "stay", "large", "rent"), ("free", "bank"), ("open", "bounded")))


def collect(axis, events, catalogue):
    # The entire stream is traversed once. Only the evaluator holds diagnostic histories.
    no_slot, empty, histories = [], [], []
    for policy in POLICIES:
        histories.append((Controller(policy), []))
    for event in events:
        request = Demand(axis, event)
        no_slot.append([request.floor(0), request.price(0)])
        empty.append([request.lower, request.upper])
        for controller, trace in histories:
            trace.append(controller.step(request))
    traces = []
    for controller, trace in histories:
        tag = signature(trace)
        catalogue[tag] = trace
        traces.append(tag)
    return dict(no_slot=no_slot, empty=empty, traces=traces)


def study(pool, axis, table, proof, terms, traces):
    require(digest(FILE.read_bytes()) == SOURCE, "wrong placement receipt")
    verified = replay(read(FILE))
    schedules = instances(pool, axis, table, proof, terms, traces)
    require(set(verified) == set(schedules), "wrong controls")
    catalogue = {}
    results = {name: collect(axis, rows, catalogue) for name, rows in schedules.items()}
    return dict(protocol=PROTOCOL, source=SOURCE, header=MASK_HEADER, idle=IDLE,
                choices=POLICIES, fields=Step._fields, results=results, catalogue=catalogue)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    axes, tables, proof = capture(corpus, args.store)
    dictionary, data = sparse(args.store, tables, proof, 0)
    emit(study(corpus, axes[0], tables[0], proof, dictionary, data[0][0]), args.archive)
