"""Check selected small-key covers directly against both native sequences and every mask."""
from bisect import bisect_left
from itertools import product

from audit_pack import require
from paired_route import CAP


def triples(flat):
    it = iter(flat)
    return zip(it, it, it, strict=True)


def actual(key, words, tables, samples):
    """Exact matching subjects and their local frame ranks in each order."""
    p, o = (words[w] for w in key)
    result = []
    for r in (0, 1):
        b = tables[r][key[r:]]
        found = []
        for i in range(b.first, b.stop):
            for x, y, z in triples(samples[r][1][i]):
                if r == 0 and (x, y) == (p, o):
                    found.append((z, i - b.first))
                if r == 1 and (x, z) == (o, p):
                    found.append((y, i - b.first))
        result.append(found)
    return result


def brute(columns, call, cap=CAP):
    """All masks and all overlap pairs. Independent capped pricing for each feasible choice."""
    def intervals(column):
        start = 1
        for high, _ in column:
            yield start, high
            start = high + 1

    def score(cells, mask):
        total, room = 0, 0
        for (_, width), use in zip(cells, mask, strict=True):
            if not use:
                room = 0
                continue
            if room < width:
                total += call
                room = cap
            total += width
            room -= width
        return total

    a, b = columns
    edges = [(i, len(a) + j) for i, (low, high) in enumerate(intervals(a))
             for j, (x, y) in enumerate(intervals(b)) if max(low, x) <= min(high, y)]
    return min(score(a, mask[:len(a)]) + score(b, mask[len(a):])
               for mask in product((False, True), repeat=len(a) + len(b))
               if all(mask[i] or mask[j] for i, j in edges))


def verify(rows, columns, cover, call):
    """Emit a row from POS whenever selected. Suppress that row if OSP was also bought."""
    a, b = rows
    target = [s for s, _ in a]
    require(target == sorted(set(target)) == [s for s, _ in b], "native roles disagree")
    require(cover.charge == brute(columns, call), "bounded cover differs from exhaustive masks")
    pos, osp = cover.chosen
    output = [s for s, i in a if pos[i]]
    fences = [end for end, _ in columns[0]]
    redundant = 0
    for s, j in b:
        if osp[j]:
            i = bisect_left(fences, s)
            if pos[i]:
                redundant += 1
            else:
                output.append(s)
    require(sorted(output) == target, "cover lost or duplicated a subject")
    return redundant
