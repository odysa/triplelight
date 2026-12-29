"""Independent small-instance optima, table enumeration and corruption controls."""

import sys
from collections import Counter
from copy import deepcopy
from itertools import combinations, product
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from denominators import score
from generate import build
from model import VERTICES, Trace, best
from verify import decode, verify


def optimize(packet):
    # Slot sets at physical batch boundaries, independent of all certificate rows.
    k = packet["capacity"]
    flat = [(c, i // 64) for c in packet["events"] for i in range(65)]
    batches = []
    offset = 0
    for n in packet["lengths"]:
        batches.append(frozenset(flat[offset : offset + n]))
        offset += n
    width = len({c for c, _ in flat})
    pending = Counter(x for b in batches for x in b)
    states = {frozenset(): 0}
    for batch in batches:
        pending.subtract(batch)
        eligible = [x for x in batch if pending[x]]
        subsets = [
            frozenset(s)
            for n in range(min(k, len(eligible)) + 1)
            for s in combinations(eligible, n)
        ]
        after = {}
        for held, cost in states.items():
            missed = batch - held
            offers = []
            for rows in range(4):
                remaining = Counter(c for c, w in missed if not rows & (1 << w))
                offers.append(
                    (width + 1) * rows.bit_count()
                    + sum(2 if x == 1 else 3 for x in remaining.values())
                )
            prior = cost + min(offers)
            for added in subsets:
                live = (held - batch) | added
                if len(live) <= k:
                    total = prior + len(added - held)
                    if live not in after or total < after[live]:
                        after[live] = total
        states = after
    assert set(states) == {frozenset()}
    return states[frozenset()]


def brute(groups, k, d, a, b):
    # Enumerate all integer shifts, recomputing offsets and rounding once.
    choices = []
    for prices, masses in groups:
        row = []
        weights = [x * a + y * b for x, y in prices]
        for t in range(d):
            table = [(w + t) // d for w in weights]
            top = max(d * f - w for f, w in zip(table, weights, strict=True))
            row.append((sum(f * x for f, x in zip(table, masses, strict=True)), top))
        choices.append(row)
    scale = sum(groups[0][1])
    return max(
        0,
        max(
            sum(x for x, _ in s) - scale * ((k * (a + b) + sum(t for _, t in s)) // d)
            for s in product(*choices)
        ),
    )


def small_tables():
    pair = [(0, 0), (1, 0), (1, 0), (2, 0)]
    mixed = [(0, 0), (1, 1), (0, 1), (1, 2)]
    both = [(0, 0), (1, 1)]
    cases = [
        (
            [(pair, [3, 0, 0, 1])] + [(mixed, [3, 0, 0, 1])] * 2 + [(both, [2, 2])] * 2,
            [0, 0, 0, 1, 1],
        ),
        (
            [(pair, [3, 0, 0, 1]), (mixed, [2, 0, 0, 2])] + [(both, [3, 1])] * 4,
            [0, 0, 1, 0, 1],
        ),
        (
            [(pair, [3, 0, 0, 1])] + [(mixed, [2, 1, 0, 1])] * 2 + [(both, [3, 1])] * 2,
            [0, 0, 0, 0, 1],
        ),
    ]
    for groups, expected in cases:
        assert [best(groups, 2, 4, *v) for v in VERTICES] == expected
        for a, b in VERTICES:
            assert best(groups, 2, 4, a, b) == brute(groups, 2, 4, a, b)
    print("Two failed candidate points and one fifth-only point checked")

    # Include arbitrary signed tables. Endpoints may span u only, or
    # either v or both. Ties after rounding must preserve the tight offset.
    count = 0
    for domain in (((0, 0), (1, 0)), ((0, 0), (0, 1), (1, 1))):
        for x, y in product(domain, repeat=2):
            points = [(0, 0), x, y, (x[0] + y[0], x[1] + y[1])]
            for a, b in (*VERTICES, (9, 6)):
                w = [a * i + b * j for i, j in points]
                for tail in product(range(-1, 4), repeat=3):
                    f = (0,) + tail
                    top = max(4 * i - j for i, j in zip(f, w, strict=True))
                    g = [(n + top) // 4 for n in w]
                    assert all(i <= j for i, j in zip(f, g, strict=True))
                    assert max(4 * i - j for i, j in zip(g, w, strict=True)) == top
                    assert top % 4 in {(-n) % 4 for n in w}
                    count += 1
    print("Signed table checks", count)
    compressed = [((2, 0), 3, 1), ((1, 2), 6, 1)]
    expanded = [(p, [1, 0, 0, 1]) for p in [pair] * 3 + [mixed] * 6]
    count = 0
    for d in range(1, 9):
        for a, b in product(range(d), repeat=2):
            assert score(compressed, 6, 2, (a, b), d) == best(expanded, 6, 2, a, b, d)
            count += 1
    print("Grouped versus expanded prices", count)


def corruptions(packet):
    trace = Trace(packet["events"], packet["lengths"])
    fixed = packet["fixed"]
    joint = packet["joins"][0]
    bridge = next(e for e in fixed if trace.spans(e, joint))
    row = packet["rows"][0]
    changes = [
        (("capacity",), 5),
        (("events", 0), "missing"),
        (("lengths", 0), 513),
        (("joins", 0), 0),
        (("fixed",), [e for e in fixed if e != bridge]),
        (("fixed", 0), False),
        (("fixed", 1), fixed[0]),
        (("primary", 0, 0), -1),
        (("primary", 0), packet["alternative"][0]),
        (("alternative", 1), []),
        (("rows", 0, "rhs", 2), row["rhs"][2] + 1),
        (("rows", 0, "choices", 0), row["choices"][1]),
        (("rows", 0, "early"), row["choices"][0]),
        (("rows", 0, "gaps", 3), row["gaps"][3] + 1),
        (("rows", 0, "fillers"), []),
    ]
    for path, value in changes:
        broken = deepcopy(packet)
        node = broken
        for i in path[:-1]:
            node = node[i]
        node[path[-1]] = value
        try:
            verify(broken)
        except AssertionError:
            continue
        raise AssertionError(f"corruption accepted at {path}")
    try:
        decode('{"capacity":4,"capacity":5}')
    except ValueError:
        return len(changes) + 1
    raise AssertionError("duplicate JSON field accepted")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("use python3 -IBS -Werror tests.py certificates.jsonl")
    first = decode(Path(sys.argv[1]).read_text().splitlines()[0])
    result = verify(first)
    assert result["capacity"] == 4 and optimize(first) == result["optimum"] == 95
    print("Independent slot-set optimum", result["optimum"])
    print("Corrupted inputs rejected", corruptions(first))
    small_tables()
    assert verify(build(14, 3))["bound_by_support_size_in_sevenths"] == [
        1149,
        1151,
        1153,
        1155,
    ]
    large = verify(build(4, 5))
    assert large["bound_by_support_size_in_sevenths"] == [
        1600,
        1602,
        1604,
        1606,
        1608,
        1610,
    ]
    assert large["local_certificates"] == 10 and not large["unsplit_subsets_checked"]
    print("Partial padding and independent local checks at three and five blocks")
