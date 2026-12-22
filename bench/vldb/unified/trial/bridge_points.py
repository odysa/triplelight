"""Independently count the native point permutation and its inverse samples."""

import bridge_grammar as grammar
from order_receipts import strict
from scale_policy import require

ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")


def dimensions(source):
    return (
        source["store"]["rows"],
        source["census"]["spo"]["subjects"],
        source["census"]["pos"]["predicates"],
    )


def limits(length, n, s, p):
    bitmap = 8 * ((n + 63) // 64)
    heap = {"pso": 16 * s, "sop": 24 * p, "osp": 24 * p}
    return {
        k + "_vectors": length + (16 << 20) + max(bitmap, heap.get(k, 0))
        for k in ("open", *ORDERS)
    }


def envelope(n, s, p):
    """Price integral packed words even when the highest allowed ID is absent."""

    def packed(count, maximum):
        return 8 * ((count * maximum.bit_length() + 63) // 64)

    words = (n + 63) // 64
    capacity = 2 * n // 17
    slots = packed(n, n - 1)
    reverse = 8 * words + packed(words, capacity) + packed(capacity, n - 1)
    groups = 2 * (8 * words + packed(words + 1, n))
    catalog = min(
        17 + 8 * n, 51 + 8 * p + packed(p + 1, n) + packed((n + 511) // 512, 2 * p - 1)
    )
    body = slots + reverse + groups + catalog
    vectors = (
        (16 << 20)
        + 24 * s
        + 12 * ((s + 3) // 4)
        + 32 * words
        + 8 * capacity
        + 16640 * p
        + body
    )
    size = 16 + 30 * 17 + 8 * (s + n) + slots + body
    return dict(
        vector_ceiling=vectors, image_ceiling=size, bytes=size, **limits(size, n, s, p)
    )


def descriptor(signature):
    require(
        len(signature) == 8 and signature[:6] == b"TLST01" and signature[7] & ~40 == 3,
        "point layout",
    )
    return grammar.LAYOUTS[signature[6:7]], signature[7]


def count(signature):
    mode, flags = descriptor(signature)
    keys = {"Flat": 1, "Cuts": 2, "Sampled": 3}[mode]
    return 3 + keys + 19 + 4 + 2 * (flags & 40).bit_count()


def sections(frame, build):
    mode, flags = descriptor(frame["signature"].encode("ascii"))
    n = frame["rows"]
    w = (n + 63) // 64
    s, p, d = build["subjects"], build["predicates"], build["labels"]
    require(n == build["rows"] and 0 < s <= n and 0 < p <= d <= n, "point shape")
    require(
        bool(flags & 8) == (s < n) and bool(flags & 32) == (d < n),
        "unexpected point directories",
    )
    tags = ["subjects", "predicates"]
    lengths = [s, d if mode == "Flat" else p]
    if mode != "Flat":
        tags.append("cuts")
        lengths.append(p + 1)
    if mode == "Sampled":
        tags.append("pages")
        lengths.append((d + 511) // 512)
    tags.extend(("objects", "reverse"))
    lengths.extend((d, d))
    # Empty staircase segments leave 19 headers and seven singleton sentinels.
    tags.extend(f"empty{i}" for i in range(19))
    lengths.extend((0, 0, 1, 0, 1, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1))
    tags.extend(("slots", "marks", "prefix", "previous"))
    lengths.extend((n, w, w, None))
    for bit, axis in ((8, "subject"), (32, "label")):
        if flags & bit:
            tags.extend((axis, axis + "_rank"))
            lengths.extend((w, w + 1))
    for name, extent, col in zip(tags, lengths, frame["columns"], strict=True):
        if extent is None:
            require(col["length"] <= 2 * n // 17, "predecessor samples")
        else:
            require(col["length"] == extent, "bad point column " + name)
        if name.startswith("empty"):
            require(col["width"] == col["base"] == 0, "hidden stair segments")
    size, _ = grammar.bill(
        frame,
        tags,
        {"pages", "reverse", "marks", "prefix", "subject_rank", "label_rank"},
    )
    require(sum(size.values()) == build["bytes"], "point size")
    return size


def build(folder, source, sig):
    table = grammar.counters(folder / "stdout")
    n, s, p = dimensions(source)
    limit = envelope(n, s, p)
    require(
        table["source"] == table["pos_source"] == table["rows"] == n
        and table["subjects"] == s
        and table["predicates"] == p
        and table["labels"] == source["census"]["pos"]["labels"]
        and table["bytes"]
        == sig["bytes"]
        <= table["image_ceiling"]
        == limit["image_ceiling"]
        and table["vector_ceiling"] == limit["vector_ceiling"] <= grammar.GRANT
        and table["rank_bytes"] == table["lookup_bytes"] == 0,
        "point construction plan",
    )
    require(
        all(table[k] == v for k, v in limits(sig["bytes"], n, s, p).items()),
        "reader reserve",
    )
    require(
        table["moved"] <= table["object_reads"] <= table["moved"] + 8 * (p - 1)
        and table["moved"] <= sig["bytes"],
        "object transfer",
    )
    parts = sections(strict(folder / "columns.json"), table)
    return dict(
        image=sig, sections=parts, header=table, index_bytes_per_triple=sig["bytes"] / n
    )


def scan(folder, phase, image):
    table = grammar.counters(folder / "stdout")
    h = image["header"]
    key = phase.action + "_vectors"
    require(
        table["verified"] == 1
        and table["rows"] == table["distinct"] == phase.rows
        and all(
            table[k] == h[k]
            for k in (
                "subjects",
                "labels",
                "bytes",
                "open_vectors",
                *(o + "_vectors" for o in ORDERS),
            )
        )
        and table[key] <= grammar.GRANT
        and table["check_reads"] > 0
        and table["reads"] > 0,
        "incomplete point scan",
    )
    if phase.action in ("spo", "pos", "ops"):
        require(table["sorted"] == table["buffered"] == 0, "hidden sort")
    else:
        require(table["sorted"] <= table["buffered"], "point heap accounting")
    return table
