"""Small boundary and mutation checks. All mutations operate in memory."""

from hashlib import sha256
from itertools import combinations_with_replacement, islice

from audit import aligned, check_run, document, encoded, table, v5_sizes
from ledger import Layout, monotone_bits, reconcile, require, words


def rejected(message, function, *args):
    try:
        function(*args)
    except ValueError as error:
        require(message in str(error), f"unexpected failure {error!s}")
    else:
        raise ValueError("accepted mutation: " + message)


def boundaries():
    require([words(n) for n in (0, 1, 63, 64, 65)] == [0, 8, 8, 8, 16], "padding")
    require(Layout(1, 1, 1, 9, 64).fields("F", 64)["main"] == 0, "one object")
    require(Layout(513, 4, 485, 9, 64).fields("H", 64)["tail"] == 0, "one cold object")
    rejected("cold alphabet", Layout(7, 3, 7, 9, 64).validate, "H")
    rejected("forward stride", Layout(513, 4, 485, 9, 128).validate, "F")
    rejected("stride", Layout(513, 4, 485, 9, 96).validate, "I")
    rejected("blocks", Layout(1024, 4, 781, 10, 64).validate, "I")
    rejected("blocks", Layout(524289, 4, 420000, 9, 64).validate, "I")
    for degree in (64, 65):
        x = Layout(513, degree, 327, 9, 64)
        actual = x.fields("I", 64)
        extra = 0 if degree == 64 else 8
        require(actual["walk"] == actual["samples"] == extra, "group boundary")
        require(actual["main"] == 584, "one packed array across blocks")

    # Exact widths for small degree multisets must fit the split upper envelope.
    for g in range(1, 7):
        for degrees in combinations_with_replacement(range(1, 6), g):
            mass = sum(degrees)
            for gaps in (0, 1, 2, 3, 4, 7):
                bits = sum(monotone_bits(d, gaps) for d in degrees)
                pooled = monotone_bits(mass, g * gaps)
                hot = sum(degrees[-3:])
                split = monotone_bits(hot, min(g, 3) * gaps)
                split += monotone_bits(mass - hot, max(g - 3, 0) * gaps)
                require(bits <= min(pooled, split), "small histogram upper envelope")


def exercise(receipt, raw, ref):
    boundaries()
    anchors, extents, scans, expected = ref["controls"]
    summary = extents["summary"]
    simultaneous = dict(extents, summary=dict(summary, simultaneous_snapshot=True))
    wrong_size = dict(
        extents, summary=dict(summary, six_index_extent_sum=summary["four_index_bytes"])
    )
    rejected("snapshot type", v5_sizes, anchors, simultaneous, scans, expected)
    rejected("six files", v5_sizes, anchors, wrong_size, scans, expected)
    rejected("stream count", v5_sizes, anchors, extents, scans[:-1], expected)
    rejected(
        "predicate order", v5_sizes, anchors, extents, scans, dict(expected, POS=expected["PSO"])
    )
    rss = dict(receipt["rss"], combined_upper=receipt["rss"]["max_child"])
    rejected("RSS", check_run, dict(receipt, rss=rss), raw, ref)
    rejected(
        "receipt lengths", check_run, dict(receipt, artifacts_before_receipt_bytes=0), raw, ref
    )
    rejected("noncanonical", document, b'{"x":1,"x":1}\n')
    rejected("inventory", check_run, receipt, dict(raw, extra=b""), ref)
    rejected("artifact pack.tsv", check_run, receipt, dict(raw, **{"pack.tsv": b""}), ref)
    rejected("image commitment", check_run, dict(receipt, image_sha256="0" * 64), raw, ref)
    rejected("orders", check_run, dict(receipt, orders={}), raw, ref)
    rejected("diagnostic", check_run, receipt, dict(raw, **{"audit.err": b"warning"}), ref)
    rejected(
        "integer syntax",
        list,
        table("streams.tsv", raw["streams.tsv"].replace(b"\n0\t", b"\n00\t", 1)),
    )
    rejected("line endings", list, table("pack.tsv", raw["pack.tsv"][:-1]))

    # A fresh inner digest must not make altered source or deployment claims valid.
    registration = document(raw["registration.json"])
    registration["expected"]["rows"] -= 1
    changed = dict(raw)
    changed["registration.json"] = encoded(registration)
    forged = dict(receipt, hashes=dict(receipt["hashes"]))
    forged["hashes"]["registration.json"] = sha256(changed["registration.json"]).hexdigest()
    rejected("registered inputs", check_run, forged, changed, ref)

    rows = aligned(ref["plan"], raw["pack.tsv"], ref["frames"], raw["streams.tsv"], ref["digests"])
    for i, (plan, record, held) in enumerate(islice(rows, 1750)):
        if i not in (0, 1, 998, 1749):
            continue
        shape, parts = reconcile(plan, record, held)
        rejected("HELD", reconcile, plan, record, dict(held, output=held["output"] + 8))
        rejected("frame identity", reconcile, plan, record, dict(held, p=0))
        rejected("plan identity", reconcile, plan, dict(record, n=record["n"] + 1), held)
        rejected("frame bytes", reconcile, plan, dict(record, actual=record["actual"] + 8), held)
        rejected("pack charge", reconcile, plan, dict(record, charged=0), held)
        rejected("histogram bounds", reconcile, plan, dict(record, hist_bits=1 << 60), held)
        for key in ("hist_bytes", "samples", "walk", "tail", "main"):
            bad = {**record, key: record[key] + 8}
            rejected("component " + key, reconcile, plan, bad, held)
        if i in (998, 1749):
            before = parts["walk"] + parts["samples"]
            after = shape.fields("I", 4096)
            delta = before - after["walk"] - after["samples"]
            require(delta == {998: 20886288, 1749: 75355832}[i], "stride witness")

    row = next(table("streams.tsv", raw["streams.tsv"]))
    for role in ("POS", "PSO"):
        bad_stream = raw["streams.tsv"].replace(row[role].encode(), b"0" * 64, 1)
        batch = aligned(ref["plan"], raw["pack.tsv"], ref["frames"], bad_stream, ref["digests"])
        rejected("stream " + role, next, batch)
