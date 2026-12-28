"""Give each reusable link an address that survives the edition boundary."""

from build import choose, geometry
from program import padded


def chains(one, keep):
    incoming = {end for i, (end, fee) in one.intervals.items() if i in keep}
    spans = {}
    for i in sorted(keep - incoming):
        j = i
        while j in keep:
            j = one.intervals[j][0]
        t, key = one.events[i]
        end = one.events[j][0]
        spans[i] = key, t, end, j
    return spans


def assign(one, keep, runs, pairs, slots):
    """Color ordinary chains into the gaps between linked prefix and suffix runs."""
    starts = {i: [] for i in pairs}
    for j, (key, *_rest) in runs.items():
        if key in starts:
            starts[key].append(j)
    labels = {}
    available = [0] * slots
    deadline = [len(one.batches)] * slots
    cyclic_first = set()
    for idx, key in enumerate(sorted(pairs)):
        first, last = starts[key][0], starts[key][-1]
        labels[first] = labels[last] = idx
        cyclic_first.add(first)
        if first == last:
            available[idx] = len(one.batches)
            deadline[idx] = 0
        else:
            available[idx] = runs[first][2]
            deadline[idx] = runs[last][1]
            assert available[idx] <= deadline[idx]
    for j, (_key, t, end, _) in runs.items():
        if j in labels:
            continue
        ok = [c for c in range(slots) if available[c] <= t and end <= deadline[c]]
        if not ok:
            return None
        color = min(ok, key=lambda c: (deadline[c], c))
        labels[j] = color
        available[color] = end
    codes = bytearray(len(one.events))
    for i, c in labels.items():
        codes[i] = (1 + c) if i in cyclic_first else (64 + c)
        while i in keep:
            i = one.intervals[i][0]
            codes[i] = 64 * (2 + int(i in keep)) + c
    begin = 0
    stream = []
    for batch in one.batches:
        end = begin + len(batch)
        stream.append(padded(bytes(codes[begin:end])).hex())
        begin = end
    return stream


def fixed(one, keep, kind):
    pressure, arcs = geometry(one, keep)
    runs = chains(one, keep)
    if kind == "pin":
        arcs = {k: (a, b) for k, a, b, _ in runs.values() if arcs.get(k) == (a, b)}
    chosen = choose(pressure, arcs, one.slots, kind == "opposite")
    limit = min(len(chosen), 63)
    links = set(sorted(chosen)[:limit])
    while True:
        program = assign(one, keep, runs, links, one.slots)
        if program is not None:
            break
        assert links
        links.remove(max(links))
    if kind == "pin":
        assert len(links) == limit
    return dict(chosen=len(chosen), links=len(links), batches=program)
