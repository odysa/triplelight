"""Replay optimal schedules and simple controls under the same fixed tariff."""

from collections import Counter


def service(misses, h, w):
    """Try each row selection. Remaining columns are independent."""

    def cost(chosen):
        columns = Counter(k % w for k in misses if not chosen >> (k // w) & 1)
        return chosen.bit_count() * (w + 1) + sum(min(2 * n, h + 1) for n in columns.values())

    return min(cost(mask) for mask in range(1 << h))


def execute(instance, keep):
    assert type(keep) is list and all(type(k) is int for k in keep)
    assert keep == sorted(set(keep)) and set(keep) <= instance.intervals.keys()
    keep = set(keep)
    resident = {}
    install = rental = fees = hits = ordinal = peak = 0
    for t, batch in enumerate(instance.batches):
        if t == instance.boundary:
            fees = len(resident)
        misses = set(batch) - resident.keys()
        rental += service(misses, instance.height, instance.width)
        hits += len(batch) - len(misses)
        for word in batch:
            if word in resident:
                assert resident.pop(word) == ordinal
            if ordinal in keep:
                install += int(word in misses)
                resident[word] = instance.intervals[ordinal][0]
            ordinal += 1
        assert len(resident) <= instance.slots
        peak = max(peak, len(resident))
    assert not resident and ordinal == len(instance.events)
    return dict(
        cost=rental + install + fees, rent=rental, writes=install, fees=fees, hits=hits, peak=peak
    )


def baseline(instance, horizon):
    """Independent recency queue for immediate admission or a known workload."""
    assert instance.boundary == len(instance.batches)
    batches = instance.batches
    store = []
    rental = installs = hits = reads = 0
    for t, batch in enumerate(batches):
        before = set(store)
        misses = set(batch) - before
        rental += service(misses, instance.height, instance.width)
        hits += len(batch) - len(misses)
        if horizon is None:
            save = list(batch)
        else:
            stop = len(batches) if horizon == "all" else t + horizon + 1
            known = {k for row in batches[t + 1 : stop] for k in row}
            save = [k for k in batch if k in known]
            reads += (len(batch) + 63) // 64
        store = ([k for k in store if k not in batch] + save)[-instance.slots :]
        if not instance.slots:
            store = []
        installs += len(set(store) - before)
    prep = instance.height * instance.width + 3 * len(instance.events) + reads if reads else 0
    return dict(
        cost=2 * (rental + installs + reads),
        rent=2 * rental,
        writes=2 * installs,
        reads=2 * reads,
        hits=2 * hits,
        prep=prep,
    )
