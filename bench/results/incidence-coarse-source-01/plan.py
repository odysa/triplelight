"""Recompute the registered layout using public frame counts, without reading a graph."""

import csv
import hashlib
import io
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from optimize import choose, frontier

HERE = Path(__file__).resolve().parent
LEDGER = "52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef"
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
PRICE = Fraction(4784920828024, 3481203)
OBJECTIVE = 656_771_600_210_904
COLUMNS = "i p n g source axes hot mode b R hist_max anchors residual frame_max".split()

if not __debug__:
    raise RuntimeError("assertions required")


def words(bits):
    return 8 * ((bits + 63) // 64)


def bound(n, g, q):
    """Bits sufficient for all records by coalescing the two histogram dimensions."""
    m, big = sorted((n, g * (q - 1)))
    if not m:
        return 0
    low = (big // m).bit_length() - 1
    return m * (low + 1) + (big >> low)


@dataclass(frozen=True, slots=True)
class Choice:
    mode: str
    block: int
    group: int
    hist: int
    anchors: int
    residual: int
    size: int
    footprint: int

    def objective(self):
        return self.footprint, self.size, self.block, self.mode, self.group


@dataclass(frozen=True, slots=True)
class Frame:
    i: int
    p: int
    n: int
    g: int
    source: int
    axes: int
    hot: int

    def choices(self):
        n, g, h = self.n, self.g, self.hot
        for b in range(9, 20):
            block = 1 << b
            q = 1 + (n - 1) // block
            if q > 1024:
                continue
            if q == 1 and b > 9:
                break
            full = bound(n, g, q)
            if g > 3:
                full = min(full, bound(h, 3, q) + bound(n - h, g - 3, q))
            hist = words(full)
            span = min(n, block)

            def offer(mode, R, samples, residual, local):
                groups = (g - 1) // R
                anchors = 8 * groups + words(samples)
                m = min(g, R)
                group = min(hist, 8 + words(bound(n - g + m, m, q)))
                size = 192 + self.axes + hist + anchors + residual
                return Choice(
                    mode, block, R, hist, anchors, residual, size, group + local
                )

            w = (g - 1).bit_length()
            yield offer("F", 64, 0, words(n * w), words(span * w))
            if g > 3:
                cold = n - h
                w = (g - 4).bit_length()
                yield offer(
                    "H",
                    64,
                    32 * (q - 1),
                    words(2 * n) + words(cold * w),
                    words(2 * span) + words(min(cold, block) * w) + 8,
                )
            for R in (64, 128, 256, 512, 1024, 2048, 4096):
                groups = (g - 1) // R
                yield offer("I", R, (b + 1) * groups * q, words(n * b), words(span * b))
                if not groups:
                    break


def frames(public):
    path = public / "evidence/frames.tsv"
    assert path.is_file() and not path.is_symlink() and path.stat().st_size < 2 << 20
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == LEDGER
    for i, row in enumerate(csv.DictReader(raw.decode().splitlines(), delimiter="\t")):
        f = Frame(*(int(row[k]) for k in "i p n g original axes hot".split()))
        assert f.i == i and 1 <= f.g <= f.n and 0 < f.hot <= f.n
        assert f.source == 128 + f.axes + int(row["fwd"]) + int(row["inv"])
        yield f


def geometry(public):
    """Verify the price certificate over every candidate, including discarded ones."""
    rows = list(frames(public))
    n = sum(f.n for f in rows)
    assert len(rows) == 8604 and n == 1_253_567_798
    capacity = 4 * n - 32 * (1 + len(rows))
    lines = []
    a, d = PRICE.numerator, PRICE.denominator
    dual = -a * capacity
    for f in rows:
        options = list(f.choices())
        dual += min(d * f.n * c.footprint + a * c.size for c in options)
        lines.append(frontier(f, options))
    picks, cert = choose(rows, lines, capacity)
    assert cert["remaining"] == 0 and Fraction(cert["price"]) == PRICE
    assert Fraction(dual, d) == Fraction(cert["dual_bound"])
    assert cert["edge_weighted_bytes"] == OBJECTIVE and cert["gap_upper_ppm"] == 916
    assert (
        0 < dual <= OBJECTIVE * d and (OBJECTIVE * d - dual) * 1_000_000 <= 916 * dual
    )
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow(COLUMNS)
    for f, p in zip(rows, picks, strict=True):
        writer.writerow(
            (
                f.i,
                f.p,
                f.n,
                f.g,
                f.source,
                f.axes,
                f.hot,
                p.mode,
                p.block.bit_length() - 1,
                p.group,
                p.hist,
                p.anchors,
                p.residual,
                p.size,
            )
        )
    data = buf.getvalue().encode()
    assert hashlib.sha256(data).hexdigest() == PLAN
    return data


if __name__ == "__main__":
    public = (
        Path(sys.argv[1])
        if len(sys.argv) == 2
        else HERE.parent / "incidence-reversible-01"
    )
    sys.stdout.buffer.write(geometry(public))
