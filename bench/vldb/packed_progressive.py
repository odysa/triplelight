#!/usr/bin/env python3
"""Check progressive frame coverage over clipped, shared-word prefixes."""
from bisect import bisect_left
from itertools import product
import json


def require(ok, why):
    if not ok:
        raise ValueError(why)


def frame_masks(data, offset, suffix, size, cardinality):
    padded = [0] * offset + [x for x in range(1, size + 1) if data >> (x - 1) & 1]
    masks, fences = [], []
    for i in range(0, len(padded), cardinality):
        frame = padded[i:i + cardinality]
        masks.append(sum(1 << (x - 1) for x in frame if x))
        fences.append(size + 1 if suffix and len(frame) < cardinality else frame[-1])
    return masks, fences


def required(query, fences, size, width):
    # A direct owner calculation can differ from the window construction
    # only when a word spans at least three logical ranks.
    ids = [x for x in range(1, size + 1) if query >> (x - 1) & 1]
    owners = {bisect_left(fences, x) for x in ids} - {len(fences)}
    windows = set()
    for word in {x // width for x in ids}:
        bits = [x for x in ids if x // width == word]
        first, last = bisect_left(fences, min(bits)), bisect_left(fences, max(bits))
        windows.update(range(first, min(last + 1, len(fences))))
    require(owners == windows, "window omitted an owner or fetched an interior rank")
    return sum(1 << rank for rank in owners)


def exhaustive(size=6, frame=3, width=2):
    """Compare the serial policy with every offline subset of verified ranks."""
    require(0 < width <= frame and size > 0, "invalid reduced model")
    cases = shared = repeated = strict = skipped = 0
    for target, offset, suffix in product(range(1, 1 << size), range(frame), (False, True)):
        masks, fences = frame_masks(target, offset, suffix, size, frame)
        demands = [required(query, fences, size, width) for query in range(1 << size)]
        subsets = range(1 << len(masks))
        contents = [sum(value for rank, value in enumerate(masks) if selected >> rank & 1)
                    for selected in subsets]
        # The comparator must inspect the owner of each potential membership.
        # Extra reads, including an eager whole-prefix pass, are permissible.
        optimum = [min(t.bit_count() for t in subsets if t & need == need) for need in subsets]
        shared += any(left.bit_length() // width == (right & -right).bit_length() // width
                      for left, right in zip(masks, masks[1:]))
        for a, first in enumerate(demands):
            require(a & contents[first] == a & target, "first answer changed")
            for b, second in enumerate(demands):
                missing = second & ~first
                known = first | missing
                visits = first.bit_count() + missing.bit_count()
                require(visits == optimum[first | second], "nonoptimal verified-rank cost")
                require(b & contents[known] == b & target, "unknown rank treated as absent")
                reread = first.bit_count() + second.bit_count()
                repeated += bool(first & second)
                strict += visits < min(reread, len(masks))
                skipped += reread - visits
                cases += 1
    return dict(domain=size, frame=frame, word=width, cases=cases, shared_word_layouts=shared,
                repeated_owner_cases=repeated, strict_vs_scan_and_reread=strict, visits_saved=skipped)


if __name__ == "__main__":
    print(json.dumps(exhaustive(), sort_keys=True))
