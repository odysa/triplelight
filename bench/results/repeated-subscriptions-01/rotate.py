"""Replay both revision protocols from bytes. Slot keys are verifier assertions only."""

from controls import service


def rotate(header, n):
    """Return the new-to-old map and the number of linked low slots."""
    if not header:
        return list(range(n)), 0
    mask = int.from_bytes(header[:8], "little")
    k = mask.bit_count()
    assert 1 <= k <= n and mask < 1 << n and len(header) == 8 + 8 * ((6 * k + 63) // 64)
    packed = int.from_bytes(header[8:], "little")
    assert packed >> (k * 6) == 0
    owners = [None] * k
    others = []
    for old in range(n):
        if mask >> old & 1:
            target = packed & 63
            assert target < k and owners[target] is None
            owners[target] = old
            packed >>= 6
        else:
            others.append(old)
    assert sorted(owners + others) == list(range(n))
    return owners + others, k


def decode(sub, program, n):
    """Mark the first incoming uses. Check the last outgoing uses of the same words."""
    fixed = "update" not in program
    mapping, linked = rotate(bytes.fromhex(program.get("update", "")), n)
    if not fixed:
        assert program["links"] == linked
    first, last, initial = {}, {}, {}
    stream = []
    for demand, b in zip(sub.demand(), program["batches"], strict=True):
        codes = bytes.fromhex(b)
        assert (
            codes.hex() == b
            and len(codes) == 8 * ((len(demand) + 7) // 8)
            and not any(codes[len(demand) :])
        )
        readers, writers, direct = [], [], []
        for word, tag in zip(demand, codes[: len(demand)], strict=True):
            if not tag:
                direct.append(word)
                continue
            if tag < 64:
                assert fixed
                op, slot, conditional = 1, tag - 1, True
            else:
                op, slot = divmod(tag, 64)
                conditional = slot < linked and slot not in first
            assert 0 <= slot < n
            if conditional:
                assert slot not in first and op == 1
                initial[slot] = word
            first.setdefault(slot, word)
            if op == 1:
                writers.append((word, slot, conditional))
            else:
                readers.append((word, slot, op == 2))
                last[slot] = (word, op)
        for word, slot, _ in writers:
            last[slot] = (word, 1)
        stream.append((readers, writers, direct))
    assert len(initial) == program["links"]
    for slot, word in initial.items():
        assert first[slot] == word and last[mapping[slot]] == (word, 2)
    return mapping, stream


def run(sub, program, epochs, slots=64):
    """The continuing state is a slot file and, for the rotating variant, an address map."""
    mapping, stream = decode(sub, program, slots)
    addresses = list(range(slots))
    cells = [None] * slots
    checks = [None] * slots
    answer = []
    for step, (dirty, source, expected) in enumerate(epochs):
        if step:
            addresses = [addresses[i] for i in mapping]
        live = set()
        hits = writes = rent = valid = 0
        bits = bytearray()
        for demand, (readers, writers, direct) in zip(sub.occurrences(), stream, strict=True):
            served = {}
            misses = set(direct)
            for key, slot, release in readers:
                loc = addresses[slot]
                assert slot in live and checks[loc] == key
                served[key] = cells[loc]
                hits += 1
                if release:
                    live.remove(slot)
            installs = []
            for key, slot, conditional in writers:
                assert slot not in live
                loc = addresses[slot]
                if step and conditional:
                    assert checks[loc] == key
                if step and conditional and key not in dirty:
                    served[key] = cells[loc]
                    hits += 1
                    valid += 1
                else:
                    misses.add(key)
                    installs.append((key, loc))
                live.add(slot)
            rent += service(misses, sub.height, sub.width)
            for key in misses:
                served[key] = source(key)
            for key, loc in installs:
                cells[loc] = served[key]
                checks[loc] = key
                writes += 1
            assert all(served[k] == expected[k] for k, _ in demand)
            bits.extend((served[k] >> bit) & 1 for k, bit in demand)
        assert not live
        truth = bytes(
            (expected[c + (i // 64) * sub.width] >> (i % 64)) & 1
            for c in sub.events
            for i in range(sub.rows)
        )
        assert bits == truth
        answer.append(
            dict(
                cost=rent + writes + valid,
                rent=rent,
                writes=writes,
                hits=hits,
                checks=valid,
                positive=sum(bits),
            )
        )
    return answer, sum(x != y for x, y in enumerate(mapping))
