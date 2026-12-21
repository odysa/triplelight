"""Offline placement audit over exact POS charges, without RDF identifiers."""
from typing import NamedTuple

from check_comparison import require
from verify_frames import BLOCK, REFERENCE

LIMIT = 256 << 10
MAX_FRAME = 27 + 24 * BLOCK


class Frame(NamedTuple):
    keys: int
    continues: bool
    local: int
    donor: int
    physical: int


def validate(frames):
    require(sorted(f.physical for f in frames) == list(range(len(frames))), "bad scatter order")
    for i, f in enumerate(frames):
        require(1 <= f.keys <= BLOCK and 27 <= f.local <= MAX_FRAME and
                (f.donor == 0 or 27 <= f.donor <= 2 * MAX_FRAME) and
                type(f.continues) is bool and (i or not f.continues), "invalid POS charge")


def greedy(frames, weight, call):
    """Apply the conservative selector and leave primary reads to the plan check."""
    return {i for i, f in enumerate(frames) if f.donor and
            (1000 + weight * f.keys) * (f.local - REFERENCE.size) >
            weight * f.keys * (f.donor + call)}


def partition(run, limit):
    """Scan all the consecutive frames of a single key in logical rank order."""
    calls = current = 0
    previous = None
    for physical, size in run:
        if previous != physical or current + size > limit:
            calls += 1
            current = 0
        previous = physical + 1
        current += size
    return calls


def charge(frames, selected, ordered, weight, call, limit=LIMIT):
    """Independently form each key's ordered overlap interval.

    The first and last keys of a mixed frame may span multiple frames.
    All intermediate keys have exactly one request each.
    """
    require(selected <= {i for i, f in enumerate(frames) if f.donor}, "impossible borrower")
    run = []
    stored = primary = donor = requests = extents = 0
    for i, f in enumerate(frames):
        if not f.continues:
            extents += partition(run, limit)
            run.clear()
        if i in selected:
            size = REFERENCE.size
            donor += f.keys * f.donor
            requests += f.keys
        else:
            size = f.local
        primary += f.keys * size
        stored += size
        entry = (i if ordered else f.physical, size)
        run.append(entry)
        if f.keys > 1:
            extents += partition(run, limit) + f.keys - 2
            run = [entry]
    extents += partition(run, limit)
    score = 1000 * stored + weight * (primary + donor + call * (requests + extents))
    return dict(stored=stored, primary=primary, extents=extents, donor=donor,
                references=len(selected), requests=requests, score=score)


def certificate(frames, ordered, weight, call, limit=LIMIT):
    """A posteriori certificate for the local selector, before and after veto."""
    selected = greedy(frames, weight, call)
    chosen = charge(frames, selected, ordered, weight, call, limit)
    minimum_runs = sum(f.keys - int(f.continues and
                       (ordered or frames[i-1].physical + 1 == f.physical))
                       for i, f in enumerate(frames))
    beyond_runs = chosen["extents"] - minimum_runs
    maximum = max((REFERENCE.size if i in selected else f.local
                   for i, f in enumerate(frames)), default=0)
    floor = limit - maximum + 1
    # Each overflow group ends before another frame of the same key.
    # Every rank in that group therefore belongs to its final key only
    # for purposes of this charge, even if several keys overlap the rank.
    require(floor > 0 and 0 <= beyond_runs * floor <= chosen["stored"],
            "invalid disjoint overflow charge")
    lower = chosen["score"] - weight * call * beyond_runs
    extra = weight * call
    scale = (1000 + weight) * floor
    require(scale * chosen["score"] <= (scale + extra) * lower, "selector bound failed")
    fallback = charge(frames, set(), True, weight, call, limit)["score"]
    return dict(runs=minimum_runs, overflows=beyond_runs, max_frame=maximum,
                lower=lower, upper=chosen["score"], fallback_lower=min(fallback, lower),
                fallback_upper=min(fallback, chosen["score"]),
                fraction=[scale + extra, scale])


def optimum(frames, ordered, weight, call, limit=LIMIT):
    """Exact global selector for a fixed placement, with a replayable witness.

    State is the used bytes in the previous key's unfinished extent.
    A no-more-expensive state with a smaller fill dominates a larger
    one. For the same future payloads its first extent always fits at
    least as long a prefix, so it can simulate the larger state's cuts.
    """
    frontier = {0: (0, 0, 0)}
    peak = generated = 0
    for i, f in enumerate(frames):
        require(max(f.local, REFERENCE.size) <= limit, "frame exceeds read cap")
        adjacent = f.continues and (ordered or frames[i-1].physical + 1 == f.physical)
        proposals = {}
        options = [(f.local, 0)] + ([(REFERENCE.size, f.donor)] if f.donor else [])
        for size, donor in options:
            extra = int(bool(donor))
            term = 1000 * size + weight * f.keys * (size + donor + call * (1 + extra))
            for used, (cost, count, bits) in frontier.items():
                joins = adjacent and used + size <= limit
                fill = used + size if joins and f.keys == 1 else size
                candidate = (cost + term - weight * call * joins,
                             count + extra, bits | (extra << i))
                if fill not in proposals or proposals[fill] > candidate:
                    proposals[fill] = candidate
                generated += 1
        frontier = {}
        best = None
        for fill, candidate in sorted(proposals.items()):
            if best is None or candidate[:2] < best:
                frontier[fill] = candidate
                best = candidate[:2]
        peak = max(peak, len(frontier))
    cost, count, bits = min(frontier.values())
    selected = {i for i in range(len(frames)) if bits & (1 << i)}
    audit = charge(frames, selected, ordered, weight, call, limit)
    require((cost, count) == (audit["score"], audit["references"]), "inconsistent oracle witness")
    return dict(cost=audit, selected=sorted(selected), peak_states=peak, generated=generated)
