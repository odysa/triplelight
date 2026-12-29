"""Finite checks of ordered projection on occurrence-level incidences.

Ranks below already incorporate the requested direction. A zero field means
unbound on that side. The independent reference sorts all incident products
by the full key before projecting. No query engine or external data is used.
"""
from collections import Counter
from itertools import groupby, product
import json


def bits(word):
    while word:
        yield (word & -word).bit_length() - 1
        word &= word - 1


def weighted_counts(words, size, scratch):
    """Combine consecutive equal masks, preserving each inner occurrence."""
    if all(word == words[0] for word in words):
        return tuple(len(words) * (words[0] >> j & 1) for j in range(size))
    live = 0
    for word, block in groupby(words):
        length = sum(1 for _ in block)
        live |= word
        for j in bits(word):
            scratch[j] += length
    result = tuple(scratch[:size])
    for j in bits(live):
        scratch[j] = 0
    return result


def check_counts():
    scratch = [0] * 128
    tested = Counter()
    for size, length in product(range(1, 5), repeat=2):
        for words in product(range(1 << size), repeat=length):
            expected = tuple(sum(word >> j & 1 for word in words) for j in range(size))
            assert weighted_counts(words, size, scratch) == expected
            assert not any(scratch)
            tested["uniform" if len(set(words)) == 1 else "mixed"] += 1
    last = 1 << 127
    long = [last | 1] * 8192 + [last]
    assert weighted_counts(long, 128, scratch) == (8192,) + (0,) * 126 + (8193,)
    assert not any(scratch)
    return dict(tested)


def fields(m, n):
    # One constant, or a nonconstant binary assignment to one side.
    # Swapping 1 and 2 covers the reversed order of a binary field.
    yield (1,) * m, (1,) * n
    for left in product((1, 2), repeat=m):
        if min(left) < max(left):
            yield left, (0,) * n
    for right in product((1, 2), repeat=n):
        if min(right) < max(right):
            yield (0,) * m, right


def pack(row):
    # Deliberately use codes opposite to rank order. Codes test identity.
    return sum((65536 - rank) << (16 * i) for i, rank in enumerate(row) if rank)


def packed_visible(outer_codes, inner_codes, projection, live):
    """Mirror the field equality test on the sorted, enabled subsequence."""
    required = 0
    for i in projection:
        required |= 65535 << (16 * i)
    changed = 0
    for code in outer_codes:
        changed |= outer_codes[0] ^ code
    if required & changed:
        return False
    if not changed:
        return True
    first_bit = (changed & -changed).bit_length() - 1
    earlier = (1 << (first_bit // 16 * 16)) - 1
    if required & earlier == required:
        return True
    previous = None
    for j in bits(live):
        value = inner_codes[j]
        if previous is not None:
            diff = value ^ previous
            if (diff & earlier) == 0 and (diff & required) != 0:
                return False
        previous = value
    return True


def visible_rule(outer, inner, projection):
    width = len(outer[0])
    varied = {i for i in range(width) if len({row[i] for row in outer}) > 1}
    if varied.intersection(projection):
        return False
    d = min(varied, default=width)
    determined = {}
    for row in inner:
        visible = tuple(row[i] for i in projection)
        if determined.setdefault(row[:d], visible) != visible:
            return False
    return True


def relations(m, n):
    """All matrices with no isolated occurrence, complete one last."""
    scratch = [0] * n
    for words in product(range(1, 1 << n), repeat=m):
        counts = weighted_counts(words, n, scratch)
        if all(counts):
            edges = [i * n + j for i, word in enumerate(words) for j in bits(word)]
            yield edges, counts


def universal(m, n, limit):
    stats = Counter()
    graphs = list(relations(m, n))
    assert len(graphs[-1][0]) == m * n
    for width in range(1, limit + 1):
        for columns in product(fields(m, n), repeat=width):
            left, right = zip(*columns)
            outer = tuple(zip(*left))
            inner = tuple(zip(*right))
            order = sorted(range(n), key=inner.__getitem__)
            codes = tuple(map(pack, outer)), tuple(pack(inner[j]) for j in order)
            keys = [tuple(x | y for x, y in zip(row, col))
                    for row in outer for col in inner]
            tests = []
            for edges, counts in graphs:
                # The first row's products have indices j, even when an
                # edge is absent. The representative only supplies output.
                candidate = [j for j in order for _ in range(counts[j])]
                tests.append((sorted(edges, key=keys.__getitem__), candidate))
            full_code = len(set(outer)) == 1
            for subset in range(1, 1 << width):
                projection = tuple(bits(subset))
                labels = [tuple(row[i] for i in projection) for row in keys]
                guard = visible_rule(outer, inner, projection)
                assert guard == packed_visible(*codes, projection, (1 << n) - 1)
                outcomes = [([labels[i] for i in truth] == [labels[j] for j in candidate])
                            for truth, candidate in tests]
                assert not full_code or guard
                assert guard == outcomes[-1] == all(outcomes)
                stats["key_projection_instances"] += 1
                stats["relation_trials"] += len(outcomes)
                if full_code:
                    stats["complete_outer_code"] += 1
                elif guard:
                    stats["additional_visible"] += 1
                else:
                    stats["refuted_by_complete_product"] += 1
                    stats["sparse_agreements_outside_guard"] += sum(outcomes)
    return dict(stats)


def all_cuts(outer, inner, edges, projection, stats):
    """Check the visibility test at each legal prefix, ignoring capacity limits."""
    width = len(outer[0])
    stop = next((i for i in range(width) if len({v[i] for v in inner}) > 1), width)
    previous = False
    for cut in range(stop + 1):
        prefixes = {}
        for i, row in enumerate(outer):
            prefixes.setdefault(row[:cut], []).append(i)
        accepted = True
        for members in prefixes.values():
            live = {j for i, j in edges if i in members}
            if not visible_rule([outer[i] for i in members], [inner[j] for j in live], projection):
                accepted = False
                break
        assert not previous or accepted
        previous = accepted
        stats["legal_routes"] += 1
        stats["admitted_routes"] += int(accepted)
    return stop, accepted


def orientation_keys(m, n, limit):
    if (m, n) == (3, 3):
        # Two four-field stress panels with each of the 16 sign patterns.
        for b in [(2, 2, 1), (1, 2, 1)]:
            for signs in product((0, 1), repeat=4):
                g, a, h, y = [tuple(3 - x if sign else x for x in col)
                              for col, sign in zip(((1, 1, 2), (1, 1, 2), (1, 2, 2), b), signs)]
                yield [(i, 0, j, 0) for i, j in zip(g, h)], [(0, i, 0, j) for i, j in zip(a, y)], (3,)
        return
    for width in range(1, limit + 1):
        for columns in product(fields(m, n), repeat=width):
            left, right = zip(*columns)
            for selection in range(1, 1 << width):
                yield tuple(zip(*left)), tuple(zip(*right)), tuple(bits(selection))


def orientations():
    stats = Counter()
    for m, n, limit in [(2, 2, 3), (2, 3, 2), (3, 3, 4)]:
        graphs = [[divmod(p, n) for p in edges] for edges, _ in relations(m, n)]
        for left, right, projection in orientation_keys(m, n, limit):
            for edges in graphs:
                a = all_cuts(left, right, edges, projection, stats)
                b = all_cuts(right, left, [(j, i) for i, j in edges], projection, stats)
                # The side varying first has the larger legal prefix length.
                chosen = a if a[0] >= b[0] else b
                assert chosen[1] == (a[1] or b[1])
                stats["instances"] += 1
                stats["admitted_instances"] += int(chosen[1])
    return dict(stats)


def boundaries(values):
    starts, ends = 1, 1 << (len(values) - 1)
    for j in range(1, len(values)):
        if values[j] != values[j - 1]:
            starts |= 1 << j
            ends |= 1 << (j - 1)
    return starts, ends


def fill(x, starts, ends, domain):
    """In each segment, mark every bit from the first hit to the end."""
    y = x | ends
    return (x | ~(y ^ (y - starts))) & domain


def word_test(h, ab, masks):
    """Proposed crossing test. Inputs are sorted by h and by (a,b)."""
    domain = (1 << len(ab)) - 1
    sa, ea = boundaries([a for a, b in ab])
    sab, eab = boundaries(ab)
    higher = 0
    n = len(h)
    while n:
        level, current = h[n - 1], 0
        while n and h[n - 1] == level:
            n -= 1
            current |= masks[n]
        ends = fill(higher, sab, eab, domain) & eab
        seeds = (ends << 1) & ~sa & domain
        if current & fill(seeds, sa, ea, domain):
            return False
        higher |= current
    return True


def extrema(h, ab, masks):
    bounds = {}
    for x, word in zip(h, masks):
        for j in bits(word):
            key = ab[j]
            lo, hi = bounds.get(key, (x, x))
            bounds[key] = min(lo, x), max(hi, x)
    keys = sorted(bounds)
    return all(i[0] != j[0] or bounds[i][1] <= bounds[j][0]
               for i, j in zip(keys, keys[1:]))


def inner_shapes(size):
    # At a boundary between a values, the b numbering can restart.
    for steps in product(range(3), repeat=size - 1):
        a = b = 1
        rows = [(a, b)]
        for step in steps:
            if step == 1:
                b += 1
            if step == 2:
                a, b = a + 1, 1
            rows.append((a, b))
        yield rows


def observed():
    """One g class. A mask can omit positions used by other g classes."""
    stats = Counter()
    for m, n in [*product(range(1, 4), repeat=2), (2, 4)]:
        scratch = [0] * n
        for steps in product((0, 1), repeat=m - 1):
            h = [1]
            for step in steps:
                h.append(h[-1] + step)
            outer = [(1, 0, x, 0) for x in h]
            left = tuple(map(pack, outer))
            for ab in inner_shapes(n):
                inner = [(0, a, 0, b) for a, b in ab]
                right = tuple(map(pack, inner))
                for masks in product(range(1, 1 << n), repeat=m):
                    triples = [(a, x, b) for x, word in zip(h, masks)
                               for j, (a, b) in enumerate(ab) if word >> j & 1]
                    truth = [b for a, x, b in sorted(triples)]
                    counts = weighted_counts(masks, n, scratch)
                    candidate = [b for (_, b), c in zip(ab, counts) for _ in range(c)]
                    ok = candidate == truth
                    assert ok == extrema(h, ab, masks) == word_test(h, ab, masks)
                    live = sum(1 << j for j, c in enumerate(counts) if c)
                    active = [inner[j] for j in bits(live)]
                    visible = packed_visible(left, right, (0, 3), live)
                    assert visible == visible_rule(outer, active, (0, 3))
                    assert not visible or ok
                    assert packed_visible(left, right, (0, 1), live)
                    assert packed_visible(left, right, (0, 2), live) == (h[0] == h[-1])
                    if len(set(masks)) == 1:
                        stats["identical_masks"] += 1
                        assert ok == visible
                    stats["cases"] += 1
                    stats["with_inactive_positions"] += int(0 in counts)
                    if h[0] == h[-1]:
                        stats["complete_outer_code"] += 1
                    elif visible:
                        stats["additional_visible"] += 1
                    elif ok:
                        stats["additional_observed"] += 1
                    else:
                        stats["rejected"] += 1
    return dict(stats)


def fixture():
    """The two-tag dispatch example, starting after reachability is known."""
    # Encounter order for inner y is z, z0, beta. Outer x values a and a0
    # have ascending ranks 1 and 2. The two t2 occurrences disagree on x.
    labels = ("z", "z0", "β")
    original = (0b011, 0b011, 0b101)
    outer4 = [(1, 0, 2, 0), (2, 0, 2, 0), (2, 0, 1, 0)]
    inner4 = [(0, 2, 0, 3), (0, 1, 0, 2), (0, 3, 0, 1)]
    tied = [(0, 1, 0, 3), *inner4[1:]]
    simple = [(0, 1), (0, 2), (0, 3)]
    probes = [
        ("tag_y", [row[:2] for row in outer4], simple, ["counts", "visible"]),
        ("tag_y_x", [row[:3] for row in outer4],
         [(*row, 0) for row in simple], ["visible"]),
        ("tag_tier_x_desc_y", outer4, inner4, ["visible"]),
        ("tag_tied_tier_x_desc_y", outer4, tied, []),
    ]
    report = {}
    for name, outer, inner, expected in probes:
        projection = (0, 3 if len(inner[0]) == 4 else 1)
        pairs = [(i, j) for i, word in enumerate(original) for j in bits(word)]
        pairs.sort(key=lambda p: tuple(x | y for x, y in zip(outer[p[0]], inner[p[1]])))
        answer = [(outer[i][0], labels[j]) for i, j in pairs]
        order = sorted(range(3), key=inner.__getitem__)
        codes = [pack(inner[j]) for j in order]
        words = [sum(((word >> j) & 1) << p for p, j in enumerate(order)) for word in original]
        mask = counts = visible = True
        copies, runs, mixed = [], 0, 0
        scratch = [0] * 3
        for rows, selection in ((outer[:1], words[:1]), (outer[1:], words[1:])):
            code = len(set(rows)) == 1
            uniform = len(set(selection)) == 1
            mask &= code and uniform
            counts &= code
            freq = weighted_counts(selection, 3, scratch)
            live = sum(1 << j for j, n in enumerate(freq) if n)
            visible &= packed_visible(list(map(pack, rows)), codes, projection, live)
            runs += live.bit_count()
            mixed += int(not uniform)
            copies.extend((rows[0][0], labels[order[j]]) for j, n in enumerate(freq)
                          for _ in range(n))
        accepted = [k for k, ok in [("mask", mask), ("counts", counts), ("visible", visible)] if ok]
        assert accepted == expected and (answer == copies) == visible
        assert (len(answer), runs, mixed) == (6, 5, 1)
        report[name] = {"accepted": accepted, "reference": answer, "candidate": copies}
    return report


def compare(outer, inner, masks, cut, column):
    merged = [tuple(x | y for x, y in zip(row, inner[j]))
              for row, word in zip(outer, masks) for j in bits(word)]
    truth = [key[column] for key in sorted(merged)]
    candidate = []
    for prefix in sorted({row[:cut] for row in outer}):
        group = [i for i, row in enumerate(outer) if row[:cut] == prefix]
        for j in sorted(range(len(inner)), key=inner.__getitem__):
            count = sum(masks[i] >> j & 1 for i in group)
            value = outer[group[0]][column] | inner[j][column]
            candidate.extend([value] * count)
    return {"reference": truth, "candidate": candidate}


def counterexamples():
    ab = [(1, 1), (1, 2)]
    assert word_test([1, 2], ab, [1, 2])
    assert not word_test([1, 2], ab, [2, 1])
    assert word_test([1, 1], ab, [2, 1])
    assert word_test([1, 2], ab, [3, 2])
    dup = [(1, 1), (1, 1), (1, 2)]
    assert not word_test([1, 2, 3], dup, [2, 4, 1])
    assert word_test([1, 2, 3], dup, [2, 1, 4])
    last = 1 << 127
    wide = [(1, 1)] * 127 + [(1, 2)]
    assert not word_test([1, 2], wide, [last, 1])
    assert word_test([1, 2], wide, [1, last])
    assert word_test([1, 2], [(1, 1)] * 128, [last, 1])

    outer = [(1, 0, 1, 0), (2, 0, 1, 0), (2, 0, 2, 0)]
    inner = [(0, 1, 0, 1), (0, 1, 0, 2), (0, 2, 0, 1)]
    short = compare(outer, inner, [4, 2, 1], 0, 3)
    long = compare(outer, inner, [4, 2, 1], 1, 3)
    assert short["reference"] == short["candidate"] == long["reference"] == [1, 2, 1]
    assert long["candidate"] == [1, 1, 2]
    outer = [(1, 0, 1), (1, 0, 2), (2, 0, 1)]
    inner = [(0, 1, 0), (0, 2, 0)]
    normal = compare(outer, inner, [1, 2, 1], 1, 2)
    reverse = compare(inner, outer, [5, 2], 0, 2)
    assert reverse["candidate"] == reverse["reference"] == normal["reference"] == [1, 2, 1]
    assert normal["candidate"] == [1, 1, 1]
    outer = [(1, 0, h, 0, 0) for h in (1, 2, 3)] + [(2, 0, 1, 0, 0)]
    inner = [(0, 1, 0, j, b) for j, b in enumerate((1, 2, 1), 1)] + [(0, 2, 0, 1, 1)]
    five = compare(outer, inner, [4, 2, 1, 8], 1, 4)
    assert five["reference"] == five["candidate"] == [1, 2, 1, 1]
    return {"empty_cut": short, "maximal_cut": long, "usual_orientation": normal,
            "reverse_orientation": reverse, "five_fields": five}


def main():
    sizes = [(2, 2, 4), (2, 3, 3), (3, 2, 3), (3, 3, 2)]
    panels = {f"{m}x{n}_through_{w}": universal(m, n, w) for m, n, w in sizes}
    total = sum((Counter(panel) for panel in panels.values()), Counter())
    return {"arithmetic": check_counts(), "universal_panels": panels, "universal_total": total,
            "orientations": orientations(), "observed": observed(),
            "dispatch_example": fixture(), "limits": counterexamples()}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run with assertions enabled")
    print(json.dumps(main(), sort_keys=True, indent=2))
