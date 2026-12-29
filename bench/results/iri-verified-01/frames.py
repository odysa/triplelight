"""Independent, finite model of the PSO subject-access counters on this fixture."""
from bisect import bisect_left
from collections import Counter
from itertools import batched

from packet import require


def bits(column):
    return (max(column) - min(column)).bit_length()


def layout(graph):
    kind, payload, small = graph
    facts = [("P", s, o) for s, values in payload.items() for o in values]
    rows = facts + [("kind", s, t) for t, ss in kind.items() for s in ss]
    iris = {v for triple in rows + [("small", s, t) for s, t in small]
            for v in triple if not v.startswith('"')}
    ids = {name: i for i, name in enumerate(sorted(iris), start=1)}
    stream = sorted(tuple(ids[x] for x in row) for row in rows)
    # The final P frame also contains kind rows. No later fence can be reached.
    frames = []
    prev = (0, 0)
    for block in batched(stream, 256):
        p, s, o = zip(*block)
        end = p[-1], s[-1]
        # Fixed V5 header and three lanes of 256 values, all IRIs in this span.
        require(len(block) == 256, "partial block")
        size = 27 + 32 * (bits(p) + bits(s) + bits(o))
        lane = (p[0] == p[-1] == ids["P"] and prev < (p[0], s[0])
                and s == tuple(range(s[0], s[0] + 256)) and bits(o) <= 16)
        frames.append((prev, end, size, lane, [(a, b) for a, b, _ in block]))
        prev = end
        if p[-1] != ids["P"]:
            break
    return kind, ids, frames, len(facts)


def model(index, join, method, width):
    kind, ids, frames, total = index
    keys = sorted((ids["P"], ids[s]) for tag in set(join["choices"]) for s in kind.get(tag, ()))
    require(len(keys) == len(set(keys)) == join["seed_rows"] >= 4096, "driver")
    work = Counter()
    for chunk in batched(keys, 8192):
        work["accepted"] += 1
        selected = []
        wanted = set(chunk)
        for i, (prev, end, size, eligible, rows) in enumerate(frames):
            # A run can straddle a fence. Keep both interval ends inclusive.
            if end < chunk[0] or prev > chunk[-1]:
                continue
            work["considered"] += 1
            work["fence_hits"] += end in wanted
            if method != "DecodeSpan" and chunk[bisect_left(chunk, prev)] > end:
                continue
            selected.append((i, size))
            hits = sum(r in wanted for r in rows)
            work["emitted"] += hits
            work["frames"] += 1
            work["selected"] += 1
            work["read_bytes"] += size
            if eligible and method == "Gather":
                work["projected"] += 1
                work["gathered"] += hits
            else:
                work["decoded"] += 1
                work["decoded_rows"] += len(rows)
        # Read adjacent selected frames together within each pull.
        for batch in batched(selected, 16):
            work["pulls"] += 1
            last, used = -2, 0
            for i, size in batch:
                if last + 1 != i or used + size > 20 * 1024:
                    work["read_calls"] += 1
                    used = 0
                last, used = i, used + size
    n = len(keys)
    work["bytes"] = work["accepted"] * (256 * 1024 + 2048) + 8 * (3 * (n + total) * width + n)
    require(work["frames"] == work["selected"] == work["projected"] + work["decoded"],
            "frame conservation")
    require(work["gathered"] <= work["emitted"] == join["matches"], "lost payload")
    return work
