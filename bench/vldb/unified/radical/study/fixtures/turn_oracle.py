"""Independent cycle accounting from the original SPO rows.

Compute groups directly from full cycles. Never deserialize the
worker's payload or invoke its transition and navigation routines.
"""

from array import array
from itertools import accumulate

PHASES = ("posting", "subject", "even", "subject", "posting")
STRIDE = 16


def probe(width, index):
    if not width:
        return 8
    return 16 + 8 * (width * index % 64 + width > 64)


def reverse(mode, owner):
    return mode == "subject" or (mode == "even" and owner % 2 == 0)


def vector_bytes(n):
    return 8 * ((n + 63) // 64)


def ceiling(n):
    return vector_bytes(n) + vector_bytes((n * (n - 1).bit_length() + 511) // 512)


def orbits(p):
    seen = bytearray(len(p))
    for a in range(len(p)):
        if seen[a]:
            continue
        x = a
        orbit = []
        while not seen[x]:
            seen[x] = 1
            orbit.append(x)
            x = p[x]
        if x != a:
            raise ValueError("non-permutation oracle")
        yield orbit


def metadata(p):
    anchors = []
    marks = [0] * ((len(p) + 63) // 64)
    for ring in orbits(p):
        if len(ring) > STRIDE:
            anchors.extend(ring[::STRIDE])
    if not anchors:
        return (lambda i: 0), (lambda i: 0)
    for x in anchors:
        marks[x // 64] |= 1 << (x % 64)
    mark_width = (max(marks) - min(marks)).bit_length()
    before = [0, *accumulate(w.bit_count() for w in marks)]
    rank_width = before[-2].bit_length()
    previous_width = (max(anchors) - min(anchors)).bit_length()

    def at(i):
        return probe(mark_width, i // 64)

    def previous(i):
        r = before[i // 64] + (marks[i // 64] & ((1 << (i % 64)) - 1)).bit_count()
        return probe(rank_width, i // 64) + probe(previous_width, r)

    return at, previous


def blank():
    return dict(gaps=0, cycles=0, eligible=0, switched=0, fields=0,
                turn_reads=0, writes=0, lines=0, tag_reads=0, tag_writes=0,
                tag_lines=0, scratch_reads=0, scratch_writes=0, temp=0,
                resident=0, peak=0)


def prediction(rows):
    n = len(rows)
    p = array("I", sorted(range(n), key=lambda i: (rows[i][1], rows[i][2], rows[i][0])))
    width = (n - 1).bit_length()
    mark, previous = metadata(p)
    costs = [blank() for _ in PHASES]
    dirty = [bytearray((width * n + 511) // 512) for _ in range(2)]
    moved = [0, 0]
    fields = [0, 0]
    switched = [0, 0]
    # For each group account for a visit, finding the anchor from
    # the smallest member, re-reading the segment, then overwriting.
    eligible = cycles = gaps = even_slots = 0
    gather = 0
    flip = [0, 0]
    first_visit = [0, 0, 0]
    for ring in orbits(p):
        short = len(ring) <= STRIDE
        for a in range(0, len(ring), STRIDE):
            group = ring[a:a + STRIDE]
            length = len(group)
            owner = group[0]
            end = p[group[-1]]
            even = owner % 2 == 0
            eligible += length >= 3
            cycles += short
            gaps += not short
            even_slots += even * length
            reads = sum(probe(width, x) for x in group)
            gather += reads + sum(mark(x) for x in group[1:])
            if not short:
                gather += mark(end)
            start = min(group)
            backwards = [owner, *group[:0:-1]]
            for idx, state in enumerate(PHASES[:3]):
                sequence = backwards if reverse(state, owner) else group
                first_visit[idx] += mark(start)
                if short:
                    first_visit[idx] += reads + sum(mark(x) for x in group[1:])
                elif start != owner:
                    tail = sequence[sequence.index(start):]
                    first_visit[idx] += sum(probe(width, x) for x in tail)
                    first_visit[idx] += sum(mark(x) for x in tail[1:]) + mark(end) + previous(end)
            if length <= 2:
                continue
            for slotset in range(2 - even):
                fields[slotset] += length
                switched[slotset] += 1
                flip[slotset] += reads
            for j, x in enumerate(backwards):
                new = backwards[j+1] if j+1 < length else end
                if p[x] == new:
                    raise ValueError("unmoved pointer in a nondegenerate reversal")
                diff = (new ^ p[x]) << (width * x % 64)
                word = width * x // 64
                while diff:
                    if diff % (1 << 64):
                        for slotset in range(2 - even):
                            dirty[slotset][word // 8] = 1
                            moved[slotset] += 8
                    word += 1
                    diff >>= 64
    scratch = ceiling(n)
    for k, old in enumerate((0, 1, 2, 1), start=1):
        subset = int(k in (2, 3))
        lines = sum(dirty[subset])
        resident = vector_bytes(n) if k == 2 else 0
        init = even_slots * 8 if k == 2 else 0
        reads = first_visit[old] + gather + flip[subset] + (eligible * 8 if k == 3 else 0)
        costs[k].update(
            gaps=gaps, cycles=cycles, eligible=eligible,
            switched=switched[subset], fields=fields[subset], turn_reads=reads,
            writes=moved[subset], lines=lines, tag_reads=init,
            tag_writes=init + resident, tag_lines=(resident + 63) // 64,
            scratch_reads=16 * n + moved[subset], scratch_writes=scratch + 8 * (n + lines),
            temp=scratch, resident=resident, peak=scratch + vector_bytes(n) * subset,
        )
    return costs
