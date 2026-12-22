"""Bind the independent six-sort process to the primary draws and their known prefix sizes."""

from itertools import permutations
from random import Random
from struct import iter_unpack

from .archive import TRACE, require
from .run import N, SEED, counters, same, text


ORDERS = tuple(permutations(range(3)))
KINDS = ("hit", "miss", "pair", "unit", "seek")
MASK = (1 << 64) - 1


def fold(rows):
    """The tile reference feeds SPO words in presentation order, then zero and the count."""

    def word(x, y):
        v = x ^ y
        rot = (v << 23) | (v >> 41)
        return (rot * 0x9E3779B97F4A7C15) & MASK

    value, size = 0, 0
    for size, row in enumerate(rows, 1):
        for item in row:
            value = word(value, item)
    return word(word(value, 0), size)


def anchors(trace, primary):
    picker = Random(SEED)
    ranks = [int(picker.random() * N) for _ in range(4)]
    same(text(primary["result/scans/ranks.json"])[:4], ranks, "primary draws")
    tasks = text(primary["result/packet/queries.json"])
    answers = text(primary["result/packet/expected.json"])
    require(len(tasks) == len(answers) == 697, "primary operations")
    samples = list(iter_unpack("<4Q", trace))
    require(len(samples) == 4, "sample count")
    points = [
        (q["contains"], a)
        for q, a in zip(tasks, answers, strict=True)
        if "contains" in q and a["cohort"] == "present"
    ]
    counts = {}
    for i, draw in enumerate(samples):
        s, p, o, absent = draw
        require(absent == o ^ (1 << 62), "wrong negative object")
        require(
            points[i][0] == [s, p, o] and points[i][1]["scalar"] == "1",
            "wrong positive",
        )
        for order, axes in enumerate(ORDERS):
            query = {"count": [order, [draw[k] for k in axes[:2]]]}
            values = {
                int(a["scalar"])
                for q, a in zip(tasks, answers, strict=True)
                if q == query
            }
            require(len(values) == 1 and min(values) > 0, "primary two-field prefix")
            counts[order, i] = values.pop()
    return ranks, samples, counts


def keys(order):
    for i in range(4):
        for kind in KINDS:
            yield order, i, kind


def logical(row, key):
    order, sample, kind = key
    counters(row, ("order", "sample", "rows", "hash"))
    require(
        (row["order"], row["sample"], row["kind"]) == (order, sample, kind),
        "probe identity",
    )
    return row["rows"], row["hash"]


def read(files, primary):
    ranks, samples, counts = anchors(files[TRACE], primary)
    records = [text(line) for line in files["extra/truth/stdout"].splitlines()]
    require(len(records) == 126, "sort coverage")
    full, small, anchored = {}, {}, 0
    for order in range(6):
        line = records[order * 21]
        counters(line, ("order", "rows", "hash"))
        require(
            line["order"] == order
            and line["rows"] == N
            and set(line) == {"order", "rows", "hash"},
            "sort size",
        )
        full[order] = N, line["hash"]
        for slot, key in enumerate(keys(order), order * 21 + 1):
            row = records[slot]
            require(
                set(row) == {"order", "rows", "hash", "kind", "sample"}, "truth fields"
            )
            size, stamp = logical(row, key)
            _, i, kind = key
            prefix = counts[order, i]
            expected = prefix if kind == "pair" else int(kind != "miss")
            require(size == expected, "probe length")
            if kind not in ("pair", "seek") or prefix == 1:
                require(
                    stamp == fold([samples[i][:3]] if size else []), "direct probe fold"
                )
                anchored += 1
            small[key] = size, stamp
    for left, right in ((0, 2), (1, 4), (3, 5)):
        for _, i, kind in keys(left):
            require(
                small[left, i, kind] == small[right, i, kind],
                "reversed prefix mismatch",
            )
    info = dict(
        sample_ranks=ranks,
        prefix_lengths=[[counts[o, i] for i in range(4)] for o in range(6)],
        full_folds=[full[o][1] for o in range(6)],
        directly_recomputed=anchored,
        sort_only=len(small) - anchored,
    )
    return full, small, info
