"""Reconstruct selected Actual intervals by width and charge every intervening scan directly."""
from bisect import bisect_left
from collections import Counter

from audit_pack import require
from frame_cache import overlap
from source_cache import complete, population, repeated
from source_fences import MASK_HEADER


def inverse(axis, span, payload):
    first, stop = span
    end = bisect_left(axis, axis[first]+payload, first+1, stop+1)
    start = bisect_left(axis, axis[stop]-payload, first, stop)
    clips = set()
    if end <= stop and axis[end]-axis[first] == payload:
        clips.add((first, end))
    if start < stop and axis[stop]-axis[start] == payload:
        clips.add((start, stop))
    return sorted(clips)


def price(axis, req, credit, clip=None):
    def reverse(first, last):
        groups = 0
        while first < last:
            next_stop = bisect_left(axis, axis[last]-event.cap, first, last)
            require(next_stop < last, "failed direct grouping")
            groups += 1
            last = next_stop
        return groups

    event = req.hit(credit, False, True)
    lo, hi = event.demand
    if clip is None:
        return reverse(lo, hi), 0
    before = reverse(lo, min(clip[0], hi))
    after = reverse(max(clip[1], lo), hi)
    return before+after, overlap(axis, clip, event.visible)


def direct(axis, rows, report):
    tally = Counter()
    for name, run in report["schedules"].items():
        events = rows if name == "corpus" else rows[::-1]
        counts = Counter(r.plan.origin for r in events)
        ranks = [i for i, r in enumerate(events) if counts[r.plan.origin] > 1]
        initial = [price(axis, item, 0)[0] for item in events]
        require(len(ranks) == 105 and sum(initial) == 220, "incidence mapping")
        for point in run["points"]:
            for goal, chain in point["actual"].items():
                scored = point["results"]["actual"][goal]
                if scored is None:
                    require(not chain, "unexpected witness")
                    tally["infeasible"] += 1
                    continue
                total = 0
                savings = 0
                cursor = 0
                for a, b, change, selected, held in chain:
                    i, j = ranks[a], ranks[b]
                    origin = events[i].plan.origin
                    require(cursor <= i < j and origin == events[j].plan.origin, "lifetime mismatch")
                    total += sum(initial[cursor:i])
                    verified = False
                    for clip in inverse(axis, events[i].core, held-MASK_HEADER):
                        reads = saved = 0
                        for k in range(i, j+1):
                            hit = clip if k > i and events[k].plan.origin == origin else None
                            cost, value = price(axis, events[k], held, hit)
                            reads += cost
                            saved += value
                        if (reads-sum(initial[i:j+1]), saved) == (change, selected):
                            verified = True
                            break
                    require(verified, "missing physical witness")
                    total += reads
                    savings += saved
                    cursor = j+1
                    tally["leases"] += 1
                    tally["billed_scans"] += j-i+1
                total += sum(initial[cursor:])
                require((total, savings) == (scored["calls"], scored["bytes_saved"]), "replay error")
                tally["schedules"] += 1
    return dict(tally)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    from cache_replay import ARCHIVE
    from lifetime_replay import FILE, read, replay
    from paired_geometry import capture, sparse
    from paired_scope import pinned
    from source_screen import verify

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    args = parser.parse_args()
    schedule = replay(read(args.archive))
    corpus = pinned(args.source)
    native, tables, proof = capture(corpus, args.store)
    terms, traces = sparse(args.store, tables, proof, 0)
    _, owners = verify(corpus, native[0], tables[0], proof, terms, traces[0][0])
    requests = complete(corpus, native[0], owners)
    require(population(native[0], requests, repeated(requests)) == read(ARCHIVE)["population"],
            "wrong geometry")
    print(json.dumps(direct(native[0], requests, schedule), sort_keys=True))
