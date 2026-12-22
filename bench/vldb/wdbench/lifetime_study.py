"""Freeze a single-slot lifetime comparison with explicit anonymous schedules."""
import argparse
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

from audit_pack import require
from cache_replay import ARCHIVE, read, replay
from lifetime import GRID, MAX_CUTS, MODES, WIDTH, options
from paired_geometry import capture, sparse
from paired_scope import pinned
from prepare import digest
from source_cache import complete, emit, population, repeated
from source_fences import MASK_HEADER
from source_screen import signature, verify


PROTOCOL = "f369dbb756838b57806755db427b40652c21ff92"
SOURCE = "c63f48f67e044854e48e3bfbb5abd8e1ddaad771822032d4c5a53739e2888b61"


def schedule(alternatives, base, budget):
    """Use states from strictly earlier deadlines so endpoints cannot overlap."""
    by_stop = defaultdict(list)
    for start, stop, offers in alternatives:
        require(0 <= start < stop, "invalid lifetime")
        if offers:
            by_stop[stop].append((start, offers))
    ends = sorted(by_stop)
    plans = [{base: (0, 0, 0)}]
    for end in ends:
        current = plans[-1].copy()
        for start, offers in by_stop[end]:
            previous = plans[bisect_left(ends, start)]
            for delta, amount, held in offers:
                for calls, (value, count, debit) in previous.items():
                    total = calls+delta
                    require(total >= 0, "negative workload cost")
                    # Remaining disjoint lifetimes can recover at most all base calls.
                    if total > budget+base:
                        continue
                    score = value+amount, count-1, debit-held
                    if total not in current or score > current[total]:
                        current[total] = score
        best = -1
        states = {}
        for calls in sorted(current):
            if current[calls][0] > best:
                best = current[calls][0]
                states[calls] = current[calls]
        plans.append(states)

    def choose(maximum):
        keys = [x for x in plans[-1] if x <= maximum]
        if not keys:
            return None
        # Non-dominated states have strictly increasing saved payload.
        reads = max(keys)
        saved, leases, charges = plans[-1][reads]
        return dict(calls=reads, bytes_saved=saved, lifetimes=-leases, total_charges=-charges)
    return dict(neutral=choose(budget), strict=choose(budget-1))


def panel(axis, requests, benchmark, catalog):
    outcome = options(axis, requests)
    require(outcome["empty"][0] == benchmark and outcome["pairs"] == 268, "different population")
    snapshots = []
    for limit, idle, cells in zip(GRID, outcome["empty"], outcome["cells"], strict=True):
        values = {}
        for name in MODES:
            rows = sorted(cells[name])
            tag = signature(rows)
            catalog[tag] = rows
            initial = idle if name == "prepaid" else benchmark
            values[name] = dict(table=tag, result=schedule(rows, initial, benchmark))
        snapshots.append(dict(limit=limit, idle=idle, arms=values))
    return dict(tested=outcome["fragments"], deadlines=outcome["pairs"], snapshots=snapshots)


def study(pool, axis, table, proof, terms, traces):
    require(digest(ARCHIVE.read_bytes()) == SOURCE, "changed placement archive")
    basis = replay(read(ARCHIVE))
    _, postings = verify(pool, axis, table, proof, terms, traces)
    requests = complete(pool, axis, postings)
    require(population(axis, requests, repeated(requests)) == basis["population"], "changed workload")
    catalog = {}
    controls = {name: panel(axis, rows, basis["baseline"], catalog)
                for name, rows in (("corpus", requests), ("reverse", requests[::-1]))}
    return dict(protocol=PROTOCOL, source=SOURCE, controls=controls, catalog=catalog,
                header=MASK_HEADER, width=WIDTH, max_cuts=MAX_CUTS, baseline=basis["baseline"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    pool = pinned(args.source)
    axes, tables, proof = capture(pool, args.store)
    words, data = sparse(args.store, tables, proof, 0)
    emit(study(pool, axes[0], tables[0], proof, words, data[0][0]), args.archive)
