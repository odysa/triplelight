"""Use anchor identities, pair symmetries and the scanned reference independently."""

import itertools
import struct
from math import isclose

from .capture import data, digest, require

ORDERS = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")
KINDS = ("hit", "miss", "pair", "unit", "seek")
SEQUENCE = list(itertools.product(range(len(ORDERS)), range(4), KINDS))
WORK = (
    "bytes",
    "directory",
    "images",
    "reads",
    "seeks",
    "leaves",
    "decoded",
    "local_read_bytes",
    "buffered",
    "sorted",
    "peak_heads",
    "peak_pending_rows",
    "peak_queue_bytes",
)


def singleton(triple):
    word = (1 << 64) - 1
    h = 0
    for value in (*triple, 0, 1):
        h ^= value
        h = ((h << 23 | h >> 41) * 0x9E3779B97F4A7C15) & word
    return 1, h


def parse(body, arm):
    entries = [data(line) for line in body.splitlines()]
    require(len(entries) == len(SEQUENCE), "wrong probe count")
    fields = {"order", "sample", "kind", "rows", "hash"}
    if arm != "reference":
        fields.add("ns")
    if arm == "E":
        fields.update(WORK)
    for key, row in zip(SEQUENCE, entries, strict=True):
        require(set(row) == fields, "probe fields")
        require(
            all(type(row[k]) is int and 0 <= row[k] < 2**64 for k in fields - {"kind"}),
            "integral counts",
        )
        require((row["order"], row["sample"], row["kind"]) == key, "request order")
        if arm != "reference":
            require(row["ns"] > 0, "zero clock")
        if arm == "E":
            require(row["bytes"] == row["directory"] + row["images"], "read accounting")
            require(row["seeks"] >= row["leaves"], "seek count")
    return entries


def answers(rows):
    return [(r["rows"], r["hash"]) for r in rows]


def anchors(raw):
    trace = raw["result/trace"]
    projection = data(raw["result/projection.json"])
    binding = data(raw["result/binding.json"])
    require(digest(trace) == projection["trace"] == binding["trace"], "trace")
    points = [list(row) for row in struct.iter_unpack("<4Q", trace)]
    require(len(points) == 4 and points == projection["anchors"], "projection")
    require(all(row[2] ^ row[3] == 1 << 62 for row in points), "negative keys")
    return [row[:3] for row in points]


def reference(raw):
    points = anchors(raw)
    compared = {}
    result = answers(parse(raw["result/truth/stdout"], "reference"))
    for (order, sample, kind), answer in zip(SEQUENCE, result, strict=True):
        hit = singleton(points[sample])
        if kind in ("hit", "unit"):
            require(answer == hit, "positive identity")
        elif kind == "miss":
            require(answer == (0, 0), "negative identity")
        else:
            axis = ORDERS[order][-1]
            key = (axis, sample, kind)
            require(compared.setdefault(key, answer) == answer, "prefix symmetry")
            rows = answer[0]
            if kind == "pair":
                require(rows > 0 and (rows > 1 or answer == hit), "prefix cardinality")
            else:
                pair = compared[axis, sample, "pair"]
                require(
                    rows == 1 and (pair[0] > 1 or answer == hit), "seek cardinality"
                )
    return result


def quantiles(ns):
    ranked = sorted(ns)
    return {f"p{q}": ranked[(len(ns) * q - 1) // 100] for q in (50, 95, 99)}


def verify(batch, arm, gold, log, report, work):
    require(answers(batch) == gold, "ordered result")
    ns = [r["ns"] for r in batch]
    require(report["request_ns"] == quantiles(ns), "nearest rank")
    require(
        len(ns) == report["requests"] and sum(ns) == report["sum_ns"], "probe clocks"
    )
    require(
        isclose(report["batch_per_s"], 1e9 * len(ns) / report["wall_ns"]), "batch rate"
    )
    require(
        isclose(report["summed_query_per_s"], 1e9 * len(ns) / sum(ns)), "request rate"
    )
    if arm == "E":
        signature = [tuple(r[k] for k in WORK) for r in batch]
        require(work.setdefault("signature", signature) == signature, "work drift")
        require(report["read_bytes"] == sum(r["bytes"] for r in batch), "bytes")
        require(report["seeks"] == sum(r["seeks"] for r in batch), "seeks")
        open_ns = 0
    else:
        open_ns = data(log)["open_ns"]
        require(open_ns == report["open_ns"], "snapshot open")
    rest = report["wall_ns"] - sum(ns) - open_ns
    require(rest >= 0, "request time exceeds wall")
    return dict(
        **report,
        other_ns=rest,
        by_order_ns={
            k: sum(x for x, r in zip(ns, batch) if r["order"] == i)
            for i, k in enumerate(ORDERS)
        },
        max_ns=max(ns),
    )
