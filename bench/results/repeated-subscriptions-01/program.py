"""Two on-demand encodings for servicing a fixed list without cross-edition payloads."""

from heapq import heapify, heappop, heappush


def padded(data):
    return data + bytes(-len(data) % 8)


def compile_plan(instance, retained):
    """Generate both encodings in the absence of any graph values."""
    assert instance.boundary == len(instance.batches) and instance.slots <= 64
    assert set(retained) <= instance.intervals.keys()
    keep = set(retained)
    free = list(range(instance.slots))
    heapify(free)
    where = {}
    moves = []
    hints = []
    base = 0
    for batch in instance.batches:
        tags = bytearray(len(batch))
        mask = bytearray((len(batch) + 7) // 8)
        for j, key in enumerate(batch):
            save = base + j in keep
            mask[j // 8] |= int(save) << (j % 8)
            if key in where:
                tags[j] = (2 + int(save)) * 64 + where[key]
                if not save:
                    heappush(free, where.pop(key))
        for j, key in enumerate(batch):
            if tags[j] == 0 and base + j in keep:
                where[key] = heappop(free)
                tags[j] = 64 + where[key]
        assert len(free) + len(where) == instance.slots
        moves.append(padded(bytes(tags)))
        hints.append(padded(bytes(mask)))
        base += len(batch)
    assert not where
    return moves, hints


def play(sub, slots, program, values):
    """Check both encodings in lockstep, including duplicate and zero answers."""
    address = [None] * slots
    directory = {}
    total_hits = total_writes = 0
    for batch, (tags, mask) in zip(sub.occurrences(), zip(*program, strict=True), strict=True):
        keys = list(dict.fromkeys(word for word, _ in batch))
        n = len(keys)
        assert len(tags) == ((n + 7) // 8) * 8 and not any(tags[n:])
        assert len(mask) == ((n + 63) // 64) * 8 and int.from_bytes(mask, "little") >> n == 0
        served = {}
        # Read old answers before recycling any of their addresses.
        for j, key in enumerate(keys):
            op, slot = divmod(tags[j], 64)
            assert (op >= 2) == (key in directory)
            assert (op & 1) == (mask[j // 8] >> (j % 8) & 1)
            if op >= 2:
                assert slot < slots and address[slot] == (key, directory[key])
                served[key] = address[slot][1]
                total_hits += 1
                if op == 2:
                    address[slot] = None
                    del directory[key]
        for j, key in enumerate(keys):
            op, slot = divmod(tags[j], 64)
            if op == 0:
                assert slot == 0
            if op < 2:
                served[key] = values[key]
            if op == 1:
                assert slot < slots and address[slot] is None
                address[slot] = key, served[key]
                directory[key] = values[key]
                total_writes += 1
        assert sum(x is not None for x in address) == len(directory)
        assert all(served[k] == values[k] for k in keys)
        yield bytes(served[k] >> bit & 1 for k, bit in batch), total_hits, total_writes
    assert not directory
