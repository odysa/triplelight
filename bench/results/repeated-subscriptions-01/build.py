"""Compile one periodic slot schedule from demand only."""

from heapq import heapify, heappop, heappush

from program import padded


def geometry(instance, plan):
    """One interval for each eligible word, in distinct batch coordinates."""
    order = instance.events
    work = 0
    pressure = [0] * len(instance.batches)
    first, last = {}, {}
    replies = set()
    keep = set(plan)
    for j, (t, k) in enumerate(order):
        first.setdefault(k, j)
        last[k] = j
        if j in keep:
            end = instance.intervals[j][0]
            replies.add(end)
            pressure[t] += 1
            pressure[order[end][0]] -= 1
    for t, delta in enumerate(pressure):
        work += delta
        assert 0 <= work <= instance.slots
        pressure[t] = work
    assert pressure[-1] == 0
    arcs = {
        key: (order[a][0], order[last[key]][0])
        for key, a in first.items()
        if a in keep and last[key] in replies
    }
    return pressure, arcs


def choose(pressure, arcs, slots, reverse=False):
    """Select the largest feasible set of eligible crossings, breaking ties by key."""
    sign = -1 if reverse else 1
    starts = [[] for _ in pressure]
    for k, (a, b) in arcs.items():
        assert 0 <= a < b < len(pressure)
        starts[a].append((-b, sign * k))

    def trial(count):
        selected = set()
        options = []
        expires = [0] * len(pressure)
        covering = 0
        for t, base in enumerate(pressure):
            covering -= expires[t]
            for item in starts[t]:
                heappush(options, item)
            while covering < base + count - slots:
                if not options or -options[0][0] <= t or len(selected) == count:
                    return None
                b, key = heappop(options)
                expires[-b] += 1
                selected.add(sign * key)
                covering += 1
        rest = sorted(arcs.keys() - selected, reverse=reverse)
        selected.update(rest[: count - len(selected)])
        return selected

    # Subsets of a feasible crossing set also fit. Find the last feasible size.
    best = set()
    high = min(len(arcs), slots)
    while len(best) < high:
        count = (len(best) + high + 1) // 2
        result = trial(count)
        if result is None:
            high = count - 1
        else:
            assert len(result) == count
            best = result
    return best


def header(incoming, outgoing):
    """A mask plus one destination per set bit. Unlisted slots fill the gaps."""
    if not incoming:
        return b""
    assert incoming.keys() == outgoing.keys()
    ordered = sorted(outgoing, key=outgoing.get)
    mask = sum(1 << outgoing[k] for k in ordered)
    payload = sum(incoming[k] << (6 * i) for i, k in enumerate(ordered))
    return mask.to_bytes(8, "little") + padded(
        payload.to_bytes((6 * len(ordered) + 7) // 8, "little")
    )


def color(instance, retained, arcs, crossing):
    """First-fit coloring with incoming claims and unreleased terminal reads."""
    incoming = {k: j for j, k in enumerate(sorted(crossing))}
    reserved = set(incoming)
    active = {}
    outgoing = {}
    free = list(range(len(crossing), instance.slots))
    heapify(free)
    stream = []
    base = 0
    for t, batch in enumerate(instance.batches):
        # The first phase only reads hits and releases exhausted intervals.
        codes = bytearray(len(batch))
        for j, key in enumerate(batch):
            if key in active:
                take = base + j in retained
                codes[j] = (2 + int(take)) * 64 + active[key]
                if not take:
                    slot = active.pop(key)
                    if key in crossing and t == arcs[key][1]:
                        outgoing[key] = slot
                    else:
                        heappush(free, slot)
        for j, key in enumerate(batch):
            if codes[j] or base + j not in retained:
                continue
            if key in reserved:
                assert t == arcs[key][0]
                reserved.remove(key)
                slot = incoming[key]
            else:
                slot = heappop(free)
            codes[j] = 64 + slot
            active[key] = slot
        owners = (
            free + list(active.values()) + list(outgoing.values()) + [incoming[k] for k in reserved]
        )
        assert sorted(owners) == list(range(instance.slots))
        stream.append(padded(bytes(codes)))
        base += len(batch)
    assert not active and not reserved
    return stream, header(incoming, outgoing)
