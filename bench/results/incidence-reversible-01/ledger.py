"""Parse both directories and independently account every retained byte."""

import csv
import hashlib
import json
from struct import unpack

MIB = 1 << 20
MAGIC = b"TLRECT02"
STOCK = b"TLSEG001"
HELD = b"TLHELD01"
PARTS = ("header", "root", "rank", "events", "tail")
OUTCOMES = ("adopt", "loss", "tie", "row_cap", "workspace")
FIELDS = "i p n g original axes fwd inv header root rank events tail hot active depth edge_levels matrix_ram wire decision output bound charged legacy".split()
if not __debug__:
    raise RuntimeError("assertions required")


def read(file, n):
    raw = file.read(n)
    assert len(raw) == n
    return raw


def directory(path, tag):
    size = path.stat().st_size
    assert 32 <= size <= 10_000_000_000
    with path.open("rb") as f:
        f.seek(-32, 2)
        code, count, n, start = unpack("<8sQQQ", read(f, 32))
        assert tag == code and 1 <= count <= min(n, 100_000) and n <= 1_300_000_000
        assert start + 32 * (count + 1) == size
        f.seek(start)
        out = []
        pos = 0
        for _ in range(count):
            p, rows, offset, length = unpack("<4Q", read(f, 32))
            assert not out or p > out[-1][0]
            assert 1 <= rows <= 300_000_000 and offset == pos
            assert (
                (248 if code == STOCK else 216)
                <= length
                <= min(3 << 30, 248 + 40 * rows)
            )
            assert length % 8 == 0
            out.append((p, rows, offset, length))
            pos += length
        assert pos == start and n == sum(x[1] for x in out)
        return out


def capacity(n, g, original):
    levels = 1 + (max(0, g - 4).bit_length() + 1) // 2
    wire = 16 + levels * (16 * ((n + 63) // 64) + 16 * ((n + 255) // 256))
    events = 12 * ((n + 63) // 64) + 64
    return (
        160 * MIB
        + 4096
        + original
        + max(10 * n + wire + 3 * events, 2 * wire + 4 * events, 8 * n + 4 * g)
    )


def verify_entry(row, max_rows, mib):
    n, g, original = row["n"], row["g"], row["original"]
    assert 0 < g <= n and row["legacy"] == int(n < 1 << 25)
    assert original == 128 + row["axes"] + row["fwd"] + row["inv"]
    bound = capacity(n, g, original)
    assert row["bound"] == bound
    guard = "row_cap" if n > max_rows else "workspace" if bound > mib * MIB else None
    if guard:
        assert all(
            row[key] == 0
            for key in PARTS
            + ("hot", "active", "depth", "edge_levels", "matrix_ram", "wire")
        )
        assert row["decision"] == guard and row["charged"] == 160 * MIB + original
    else:
        assert row["charged"] == bound and row["wire"] <= row["matrix_ram"]
        assert 160 * MIB + original + row["matrix_ram"] + row["wire"] <= bound
        bits = max(0, g - 4).bit_length()
        cold = n - row["hot"]
        active = row["active"]
        assert (
            0 <= cold < n and (cold == 0) == (g <= 3) and 0 <= active <= (n + 63) // 64
        )
        levels = [(n, 2)] + [(cold, min(2, bits - i)) for i in range(0, bits, 2)]
        assert row["edge_levels"] == sum(x for x, d in levels) and row["depth"] == len(
            levels
        )
        data = [8 * d * ((x + 63) // 64) for x, d in levels]
        ranks = sum(
            8 * ((((x - 1) // 256) * (1 << d) * (2 if x <= 65536 else 4) + 7) // 8)
            for x, d in levels
        )
        pieces = [16, data[0], ranks, 12 * active + 4 * (active % 2), sum(data[1:])]
        assert [row[key] for key in PARTS] == pieces and sum(pieces) == row["wire"]
        delta = row["wire"] - row["fwd"] - row["inv"]
        assert row["decision"] == (
            "adopt" if delta < 0 else "tie" if delta == 0 else "loss"
        )
    assert row["charged"] <= mib * MIB
    saved = row["fwd"] + row["inv"] - row["wire"] if row["decision"] == "adopt" else 0
    assert row["output"] == original - saved and saved >= 0


def parse(path, max_rows, mib):
    rows = []
    with path.open() as f:
        inp = csv.DictReader(f, delimiter="\t")
        assert inp.fieldnames == FIELDS
        for i, line in enumerate(inp):
            item = {
                k: (value if k == "decision" else int(value))
                for k, value in line.items()
            }
            assert item["i"] == i and item["decision"] in OUTCOMES
            assert all(v >= 0 for k, v in item.items() if k != "decision")
            assert item["p"] < 1 << 64 and (not rows or item["p"] > rows[-1]["p"])
            assert 1 <= item["n"] <= 300_000_000
            assert 248 <= item["original"] <= min(248 + 40 * item["n"], 3 << 30)
            assert 216 <= item["output"] <= item["original"]
            assert all(item[key] % 8 == 0 for key in ("axes", "fwd", "inv", "wire"))
            assert item["axes"] >= 72 and min(item["fwd"], item["inv"]) >= 24
            verify_entry(item, max_rows, mib)
            rows.append(item)
    assert rows
    return rows


class Reader:
    def __init__(self, file):
        self.file = file
        self.digest = hashlib.sha256()

    def take(self, n):
        data = read(self.file, n)
        self.digest.update(data)
        return data

    def consume(self, n, other=None, packet=None):
        while n:
            k = min(n, MIB)
            b = self.take(k)
            if other is not None:
                assert other.take(k) == b
            if packet is not None:
                packet.update(b)
            n -= k

    def finish(self, n):
        self.consume(32 * (n + 1))
        assert not self.file.read(1)
        return self.digest.hexdigest()


def column(left, right, expected, optional=False):
    head = left.take(24)
    if right is not None:
        assert head == right.take(24)
    n, base, code = unpack("<3Q", head)
    assert n == expected or (optional and n == 0)
    if n == 0:
        assert base == code == 0
    if code <= 64:
        size = 8 * ((code * n + 63) // 64)
    elif code == 65:
        assert n >= 2
        size = 0
    else:
        assert 134 <= code <= 138
        step = 1 << (code - 128)
        size = 16 * ((n + step - 1) // step) + 8 * base
    left.consume(size, right)
    return size + 24


def check_frame(left, right, r):
    n, p, g = r["n"], r["p"], r["g"]
    ref = (MAGIC, 1, n, p, n, g, 3)
    adopt = r["decision"] == "adopt"
    mode = (r["wire"] << 8) | 0xA7 if adopt else 3
    assert unpack("<8s6Q", left.take(56)) == ref
    assert unpack("<8s6Q", right.take(56)) == ref[:-1] + (mode,)
    axes = column(left, right, n)
    assert column(left, None if adopt else right, n) == r["fwd"]
    packet = "-"
    if adopt:
        mark = right.take(16)
        assert unpack("<8sII", mark) == (
            b"TLSLSD01" if n <= 65536 else b"TLSLSD02",
            2,
            r["active"],
        )
        wire = hashlib.sha256(mark)
        right.consume(r["wire"] - 16, packet=wire)
        packet = wire.hexdigest()
    axes += column(left, right, g)
    assert column(left, None if adopt else right, n, True) == r["inv"]
    axes += column(left, right, g)
    assert r["axes"] == axes
    assert [column(left, right, q) for q in (g, g, 0)] == [24, 24, 24]
    return packet


def compare(source, target, rows, packet_log):
    old = directory(source, STOCK)
    new = directory(target, HELD)
    with (
        source.open("rb") as src,
        target.open("rb") as dst,
        packet_log.open("x") as log,
    ):
        left, right = Reader(src), Reader(dst)
        log.write("predicate\tpacket_sha256\n")
        for a, b, r in zip(old, new, rows, strict=True):
            assert a[:2] == b[:2] == (r["p"], r["n"])
            assert (a[3], b[3]) == (r["original"], r["output"])
            assert src.tell() == a[2] and dst.tell() == b[2]
            packet = check_frame(left, right, r)
            log.write(f"{r['p']}\t{packet}\n")
            assert src.tell() == a[2] + a[3] and dst.tell() == b[2] + b[3]
        return left.finish(len(rows)), right.finish(len(rows))


def save(path, obj):
    with path.open("x") as out:
        json.dump(obj, out, indent=2, sort_keys=True)
        out.write("\n")


def report(rows, source_bytes, target_bytes):
    def cohort(group):
        take = [x for x in group if x["decision"] == "adopt"]
        keep = [x for x in group if x["decision"] != "adopt"]

        def count(x):
            return sum(r["n"] for r in x)

        def sums(key, x):
            return sum(r[key] for r in x)

        n = count(group)
        stats = dict(
            predicates=len(group),
            edges=n,
            source_frames=sums("original", group),
            output_frames=sums("output", group),
        )
        stats["savings"] = stats["source_frames"] - stats["output_frames"]
        stats["legacy_savings"] = sum(
            x["original"] - x["output"] for x in take if x["legacy"]
        )
        stats["avoided_expansion"] = sum(
            x["wire"] - x["fwd"] - x["inv"] for x in keep if x["decision"] == "loss"
        )
        stats["newly_covered_savings"] = stats["savings"] - stats["legacy_savings"]
        stats["fallback_navigation"] = sums("fwd", keep) + sums("inv", keep)
        stats["adopted_navigation"] = sums("wire", take)
        stats["all_attempted_forced_delta"] = (
            stats["avoided_expansion"] - stats["savings"]
        )
        stats["measured_candidates"] = sum(x["wire"] > 0 for x in group)
        for verdict in OUTCOMES:
            selected = [x for x in group if x["decision"] == verdict]
            stats[verdict + "_frames"] = len(selected)
            stats[verdict + "_edges"] = count(selected)
        return stats

    pieces = dict(
        directory=32 * len(rows),
        footer=32,
        headers=56 * len(rows),
        singletons=72 * len(rows),
        axes=sum(x["axes"] for x in rows),
    )
    stock = {**pieces, **{k: sum(x[k] for x in rows) for k in ("fwd", "inv")}}
    held = {
        **pieces,
        **{k: sum(x[k] for x in rows if x["decision"] == "adopt") for k in PARTS},
        **{
            "fallback_" + k: sum(x[k] for x in rows if x["decision"] != "adopt")
            for k in ("fwd", "inv")
        },
    }
    assert sum(stock.values()) == source_bytes and sum(held.values()) == target_bytes
    all_rows = cohort(rows)
    n = all_rows["edges"]
    buckets = [
        (1, 63),
        (64, 4096),
        (4097, 65536),
        (65537, 1 << 20),
        ((1 << 20) + 1, (1 << 25) - 1),
        (1 << 25, 300_000_000),
    ]
    by_size = {
        f"{lo}-{hi}": cohort([x for x in rows if lo <= x["n"] <= hi])
        for lo, hi in buckets
    }
    assert sum(b["edges"] for b in by_size.values()) == n

    def extrema(key):
        x = max(rows, key=key)
        return dict(p=x["p"], n=x["n"], value=key(x))

    return dict(
        all=all_rows,
        by_size=by_size,
        source=stock,
        alternate=held,
        bytes_stock=sum(stock.values()),
        bytes_adaptive=sum(held.values()),
        bytes_if_legacy_cap_also_applied=sum(stock.values())
        - all_rows["legacy_savings"],
        bytes_per_triple_stock=sum(stock.values()) / n,
        bytes_per_triple_adaptive=sum(held.values()) / n,
        largest_frame=extrema(lambda x: x["n"]),
        largest_admitted_bound=extrema(lambda x: x["charged"]),
        largest_saved=extrema(lambda x: x["original"] - x["output"]),
        largest_avoided_loss=extrema(lambda x: max(0, x["wire"] - x["fwd"] - x["inv"])),
    )
