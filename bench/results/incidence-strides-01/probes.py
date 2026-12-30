"""Logical bytes for a fixed reference reader with known predicate extents."""

from hashlib import sha256
from collections import Counter
from study import Reader, Image
import json
import struct

OPS = ("pso", "pos", "select", "rank")
METRICS = ("bytes", "calls", "origin_pages", "image_pages")
SEED = b"TL-STRIDE-01\0"
COUNT = 24


def schedule(s):
    for i, (before, after) in s.targets.items():
        p = s.a[i]
        n, g, block = p["n"], p["g"], 1 << p["b"]
        rows = [0, 1, block - 1, block, block + 1, n // 2, n - 2, n - 1]
        labels = [0, 1, before - 1, before, after - 1, after, g - 2, g - 1]
        for k in range(COUNT):

            def draw(axis):
                h = sha256(SEED + struct.pack("<3Q", i, k, axis)).digest()
                return int.from_bytes(h[:8], "little")

            row = rows[k] if k < 8 else draw(0) % n
            x = labels[k] if k < 8 else draw(1) % g
            assert 0 <= row < n and 0 <= x < g
            for op in OPS:
                yield dict(frame=i, probe=k, op=op, row=row, x=x, draw=draw(2))


class KnownFrame(Image):
    """Count all reads inside one frame. Include actual and rebased alignment."""

    def __init__(self, fd, t, start, offset):
        super().__init__(fd)
        self.start, self.offset = start, offset
        self.t = t
        self.zero = set()
        self.full = set()

    def extent(self, p):
        assert p == self.t["p"]
        return self.t["n"], self.start, self.start + self.t["actual"]

    def read(self, kind, at, n):
        lo = at - self.start
        assert 0 <= lo <= lo + n <= self.t["actual"]
        data = super().read(kind, at, n)
        if n:
            for base, ledger in ((lo, self.zero), (lo + self.offset, self.full)):
                ledger.update(range(base // 4096, 1 + (base + n - 1) // 4096))
        return data

    def charge(self):
        return dict(
            bytes=self.total,
            calls=self.calls,
            origin_pages=len(self.zero),
            image_pages=len(self.full),
            regions=dict(self.byte_count),
        )


def measure(image, c):
    r = Reader(image, image.t["p"])
    op, row, x = c["op"], c["row"], c["x"]
    if op == "rank":
        answer = (r.rank(x, row),)
    elif op == "select":
        # The degree read is charged; k is chosen before any sample lookup.
        k = c["draw"] % r.degree(x)
        answer = (k, r.select(x, k))
    else:
        answer = r.at(op, row)
    digest = sha256(struct.pack("<" + "Q" * len(answer), *answer)).hexdigest()
    return image.charge() | dict(answer=digest)


def run(s, pair, proof, log):
    roots = {r["frame"]: r for r in proof["replaced"]}
    with s.old.open("rb") as a, pair.open("rb") as b, log.open("x") as out:
        for c in schedule(s):
            i = c["frame"]
            r = roots[i]
            row = {"case": c}
            for arm, fd, t, start, offset in (
                ("A", a, s.pa[i], r["source_offset"], r["source_offset"]),
                ("B", b, s.pb[i], r["subfile_offset"], r["virtual_offset"]),
            ):
                image = KnownFrame(fd.fileno(), t, start, offset)
                try:
                    row[arm] = measure(image, c)
                except (
                    ValueError,
                    AssertionError,
                    OSError,
                    IndexError,
                    OverflowError,
                ) as exc:
                    row[arm] = image.charge() | dict(
                        error=type(exc).__name__, why=str(exc)[:140]
                    )
            out.write(json.dumps(row, sort_keys=True) + "\n")
            out.flush()
    return summarize(s, log)


def summarize(s, log):
    raw = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(raw) == len(s.targets) * len(OPS) * COUNT
    for case, record in zip(schedule(s), raw, strict=True):
        assert record["case"] == case
        a, b = record["A"], record["B"]
        assert "error" not in a and "error" not in b and a["answer"] == b["answer"], (
            case
        )
        for item in (a, b):
            assert all(type(item[k]) == int and item[k] > 0 for k in METRICS)
            assert item["bytes"] == sum(item["regions"].values()) <= 32 << 20
            assert item["calls"] <= 65536
            assert len(bytes.fromhex(item["answer"])) == 32
    result = {}
    for frame in s.targets:
        for op in OPS:
            cohort = [
                r for r in raw if r["case"]["frame"] == frame and r["case"]["op"] == op
            ]
            assert len(cohort) == COUNT

            def summary(values):
                vals = sorted(values)
                return dict(
                    total=sum(vals),
                    p50=vals[(50 * COUNT - 1) // 100],
                    p95=vals[(95 * COUNT - 1) // 100],
                    maximum=vals[-1],
                )

            stats = dict(pairs=COUNT)
            for name in METRICS:
                a = [r["A"][name] for r in cohort]
                b = [r["B"][name] for r in cohort]
                delta = [y - x for x, y in zip(a, b, strict=True)]
                stats[name] = dict(
                    A=summary(a),
                    B=summary(b),
                    B_minus_A=summary(delta),
                    larger=sum(v > 0 for v in delta),
                    same=delta.count(0),
                    smaller=sum(v < 0 for v in delta),
                )
            for arm in ("A", "B"):
                regions = Counter()
                for r in cohort:
                    regions.update(r[arm]["regions"])
                stats[arm + "_regions"] = dict(regions)
            result[f"{frame}/{op}"] = stats
    return result
