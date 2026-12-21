"""Enumerate equality patterns and verdicts, including a failed mask placement."""
import json

LOW = (1 << 32) - 1


def words(limit, prefix=(), distinct=0):
    """First-occurrence numbering gives one representative per partition."""
    yield prefix, distinct
    if len(prefix) < limit:
        for key in range(distinct+1):
            yield from words(limit, (*prefix, key), max(distinct, key+1))


def directory(word):
    # Make both endpoint halves nonzero before borrowing. Store a payload
    # position so duplicate endpoints do not disguise reordering.
    original = [[i, (LOW-d) << 32 | d+1, (d+1) << 32 | LOW-d] for i, d in enumerate(word)]
    rows = [r.copy() for r in original]
    pairs = []
    for i, d in enumerate(word):
        if rows[i] != original[i]:
            raise ValueError("head overwrote a future endpoint")
        if d == len(pairs):
            pairs.append(rows[i][1:])
            head = 0
        else:
            head = rows[d][2]
        rows[i][1] = (head & LOW) << 32 | d
        rows[d][2] = ((head >> 32)+1) << 32 | i+1
        if [[r[0], *pairs[r[1] & LOW]] for r in rows[:i+1]] != original[:i+1]:
            raise ValueError("rollback failure")
    return rows


def replay(grouped, accepts, width, invert, wrong_placement=False):
    """Use occurrence chains, then stable compaction with no external mask."""
    rows = [r.copy() for r in grouped]
    chunks = (len(rows)+width-1)//width
    start = 0 if wrong_placement else len(rows)-chunks
    for row in rows[start:start+chunks]:
        row[2] &= LOW
    visits = 0
    for d, yes in enumerate(accepts):
        if yes == invert:
            continue
        head = rows[d][2] & LOW
        while head:
            pos = head-1
            if visits >= len(rows) or rows[pos][1] & LOW != d:
                raise ValueError("broken occurrence list")
            rows[start+pos//width][2] |= 1 << (32+pos%width)
            head = rows[pos][1] >> 32
            visits += 1
    kept = 0
    for chunk in range(chunks):
        bits = rows[start+chunk][2] >> 32
        for pos in range(chunk*width, min(len(rows), (chunk+1)*width)):
            if bool((bits >> (pos % width)) & 1) != invert:
                rows[kept], rows[pos] = rows[pos], rows[kept]
                kept += 1
    return [row[0] for row in rows[:kept]], visits


def report(limit=7):
    assignments = cases = complements = 0
    for word, d in words(limit):
        cases += 1
        grouped = directory(word)
        for mask in range(1 << d):
            assignments += 1
            choices = [bool(mask & (1 << j)) for j in range(d)]
            expected = [i for i, j in enumerate(word) if choices[j]]
            weighted = sum(grouped[j][2] >> 32 for j, yes in enumerate(choices) if yes)
            if weighted != len(expected):
                raise ValueError("incorrect multiplicity")
            reverse = weighted > len(word)//2
            complements += int(reverse)
            for width in (2, 3, 32):
                for invert in (False, True):
                    answer, visits = replay(grouped, choices, width, invert)
                    if answer != expected or visits != (len(word)-weighted if invert else weighted):
                        raise ValueError("incorrect acceptance mask")
    # A first-chunks layout moves a future mask at row 1 into row 0
    # before the second chunk reads that mask. The last survivor vanishes.
    word = (0, 1) + (0,)*30 + (1,)
    grouped = directory(word)
    bad, _ = replay(grouped, [False, True], 32, False, wrong_placement=True)
    good, _ = replay(grouped, [False, True], 32, False)
    if bad != [1] or good != [1, 32]:
        raise ValueError("counterexample did not reproduce")
    return dict(max_n=limit, partitions=cases, assignments=assignments, complements=complements,
                widths=[2, 3, 32], sides=2, negative=dict(labels=word, prefix=bad, suffix=good))


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
