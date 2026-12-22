"""Bounded reverse grammar only. Independently bill each physical column."""

from struct import Struct

from flow_checks import integer
from scale_policy import require

FILE = Struct("<8sQ")
COLUMN = Struct("<QQB")
LAYOUTS = {b"A": "Flat", b"B": "Cuts", b"C": "Sampled"}
CAP = 65_536
GRANT = 23 << 30
SWEEP = 6 << 30


def grammar_count(magic):
    require(magic[:3] == b"TLR" and magic[4:] in (b"D003", b"D006"), "grammar layout")
    return {"Flat": 13, "Cuts": 14, "Sampled": 15}[LAYOUTS[magic[3:4]]]


def inspect(path, count=grammar_count):
    """Capture descriptors and file offsets without materializing any column."""
    with path.open("rb") as src:
        magic, rows = FILE.unpack(src.read(FILE.size))
        fields = []
        for _ in range(count(magic)):
            offset = src.tell()
            n, base, width = COLUMN.unpack(src.read(COLUMN.size))
            require(n <= rows + 1 and width <= 64, "integer extent")
            fields.append(dict(offset=offset, length=n, base=base, width=width))
            src.seek(8 * ((n * width + 63) // 64), 1)
        require(src.tell() == path.stat().st_size, "truncated or extra packed column")
    return dict(signature=magic.decode("ascii"), rows=rows, columns=fields)


def components(frame, build):
    """Mirror Relation::body for the ordinary reverse encodings only."""
    m = frame["signature"].encode("ascii")
    require(m[:3] == b"TLR" and m[4:] in (b"D003", b"D006"), "signature")
    mode = LAYOUTS[m[3:4]]
    n = frame["rows"]
    require(
        integer(n) and n == build["rows"] and mode == build["predicate_mode"],
        "image type",
    )
    tags = ["subjects", "starts", "lengths", "predicates"]
    if mode != "Flat":
        tags.append("cuts")
    if mode == "Sampled":
        tags.append("pages")
    tags += [
        "objects",
        "label_ends",
        "tokens",
        "links",
        "reverse",
        "head_ends",
        "marks",
        "prefix",
        "previous",
    ]
    size, counts = bill(
        frame, tags, {"pages", "links", "reverse", "head_ends", "marks", "prefix"}
    )
    d, c, h = build["labels"], build["tokens"], build["heads"]
    links = counts["links"]
    preds = build["predicates"]
    require(
        0 < preds <= d <= c <= n
        and 0 < h <= c
        and counts["lengths"] == counts["starts"] == links
        and (h == links if links else h == build["subjects"])
        and counts["subjects"] == build["subjects"]
        and counts["predicates"] == (d if mode == "Flat" else preds)
        and counts.get("cuts", preds + 1) == preds + 1
        and counts.get("pages", (d + 511) // 512) == (d + 511) // 512
        and counts["objects"] == counts["reverse"] == d
        and counts["label_ends"] == d + 1
        and counts["tokens"] == c
        and counts["head_ends"] == h + 1
        and counts["marks"] == counts["prefix"] == (c + 63) // 64
        and counts["previous"] <= 2 * c // 17
        and sum(size.values()) == build["bytes"],
        "inconsistent grammar shape",
    )
    return size


def counters(path):
    fields = {}
    for token in path.read_text().split():
        k, value = token.split("=", 1)
        require(k not in fields, "duplicate grammar field")
        if k == "predicate_mode":
            require(value in LAYOUTS.values(), "unknown predicate encoding")
            fields[k] = value
        else:
            require(value.isascii() and value.isdecimal(), "noninteger counter")
            fields[k] = int(value)
    return fields


def validate_build(result, census, plan, frame, length):
    spo, pos = census["spo"], census["pos"]
    require(
        result["source"]
        == result["pos_source"]
        == result["rows"]
        == spo["rows"]
        == pos["rows"]
        and result["receipt_match"] == 1
        and result["vector_ceiling"] == plan["vector_ceiling"] <= GRANT
        and result["bytes"]
        == length
        <= result["image_ceiling"]
        == result["enforced_bytes"]
        == plan["image_ceiling"]
        and all(
            result[k] == spo[k]
            for k in ("subjects", "heads", "tokens", "giants", "span", "s_range")
        )
        and all(result[k] == pos[k] for k in ("labels", "predicates")),
        "grammar build or census drift",
    )
    moved = result["moved"]
    require(
        moved <= length
        and moved <= result["object_reads"] <= moved + 8 * (pos["predicates"] - 1),
        "object merge traffic",
    )
    return components(frame, result)


def bill(frame, tags, navigation):
    n = frame["rows"]
    size = dict(framing=FILE.size, payload=0, navigation=0, replicas=0)
    counts = {}
    offset = FILE.size
    for name, col in zip(tags, frame["columns"], strict=True):
        k, w = col["length"], col["width"]
        require(
            all(integer(x) for x in col.values())
            and col["offset"] == offset
            and k <= n + 1
            and w <= 64
            and col["base"] < 1 << 64,
            "column descriptor",
        )
        body = 8 * ((k * w + 63) // 64)
        role = "payload"
        if name in navigation:
            role = "navigation"
        if name == "previous":
            role = "replicas"
        counts[name] = k
        size["framing"] += COLUMN.size
        size[role] += body
        offset += COLUMN.size + body
    require(offset == sum(size.values()), "physical coverage")
    return size, counts
