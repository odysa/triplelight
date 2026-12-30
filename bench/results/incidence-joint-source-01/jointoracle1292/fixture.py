"""Original-edge projections for deterministic in-memory SEG test cases."""
from collections import Counter
from itertools import product
from pathlib import Path
from struct import pack
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack import column, encode, image

MAX = (1 << 64) - 1
HEADER = b"frame\tn\tnnz\tq11\tq21\tq12\tq22\twedge\tbalanced\tupper\thubs\tmaxprod\n"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def cases():
    universe = list(product((0, 17, MAX), (0, 31, MAX)))
    for mask in range(1, 512):
        yield mask - 1, [edge for i, edge in enumerate(universe) if (mask >> i) & 1]
    lengths = (1, 63, 64, 65, 127, 128, 129, 1025, 1)
    varied = [(i, j) for i, d in enumerate(lengths) for j in range(d)]
    yield 777, varied
    yield 778, [(j, i) for i, j in varied]
    yield 850, list(product(range(16), range(16)))
    yield 851, list(product(range(15), range(17)))
    yield 852, list(product(range(17), range(15)))
    # Three colliding degree pairs with no object shared across subjects.
    yield 900, [(u, 500*u + j) for u, d in enumerate((1, 65, 129)) for j in range(d)]
    yield 901, [(5, j) for j in range(257)] + [(5, 1)]
    yield 902, [(j, 5) for j in range(257)]
    core = set(product(range(4), repeat=2)) | {(0, 4), (4, 0), (5, 5)}
    yield MAX-1, core
    yield MAX, core ^ {(0, 0), (0, 5), (5, 0), (5, 5)}


def truth(fid, edges):
    r = Counter(i for i, j in edges)
    c = Counter(j for i, j in edges)
    raw = [(r[i], c[j]) for i, j in edges]
    cells = Counter(raw)
    counts = tuple(sum(d**a * e**b for d, e in raw) for a, b in ((1, 1), (2, 1), (1, 2), (2, 2)))
    if fid < 511:
        # Literal alias choices allow replacement and need no degree products.
        expanded = 0
        for u, v in edges:
            left = [j for i, j in edges if i == u]
            right = [i for i, j in edges if j == v]
            expanded += sum(1 for _ in product(left, left, right, right))
        check(expanded == counts[-1], "literal q22 mismatch")
    values = (fid, len(edges), len(cells), *counts,
              sum((d-1)*(e-1) for d, e in raw),
              sum(d == e for d, e in raw), sum(d < e for d, e in raw),
              sum(min(d, e) >= 16 for d, e in raw), max((d*e for d, e in raw), default=0))
    packet = pack("<IIQ", fid, len(cells), len(edges))
    packet += b"".join(pack("<IIQ", d, e, h) for (d, e), h in sorted(cells.items()))
    return packet, ("\t".join(map(str, values)) + "\n").encode("ascii")


def negative():
    # Independently perturb each active axis in a single two-by-two relation.
    for name, index, values, reason in (
        ("repeated", 4, [0, 2, 0, 3], "reused inverse slot"),
        ("same-row", 4, [0, 1, 2, 3], "duplicate or descending subject"),
        ("descending", 4, [2, 0, 1, 3], "duplicate or descending subject"),
        ("past-end", 4, [0, 4, 1, 3], "inverse slot"),
        ("row-order", 1, [1, 0, 1, 1], "subject order"),
        ("row-wide", 1, [0, 0, 0, 1], "row exceeds object count"),
        ("empty", 3, [0, 4], "object extent"),
        ("short", 3, [2, 3], "object coverage"),
        ("long", 3, [2, 5], "object extent"),
        ("objects", 5, [7, 7], "object order"),
    ):
        frame = encode(7, list(product(range(2), repeat=2)))
        frame[index] = column(values)
        yield name, image([(7, 4, b"".join(frame))]), reason
    frame = encode(7, [(0, 0), (1, 1)])
    frame[4] = column([0, 1])
    yield "identity", image([(7, 2, b"".join(frame))]), "redundant identity inverse"


def prepare():
    frames, changed, blobs, rows = [], [], [], []
    for fid, (predicate, raw) in enumerate(cases()):
        edges = sorted(set(raw))
        n = len(edges)
        packet, line = truth(fid, edges)
        blobs.append(packet)
        rows.append(line)
        axes = encode(predicate, edges, paged=n >= 128)
        frames.append((predicate, n, b"".join(axes)))
        axes[2] = column([0] * n)
        changed.append((predicate, n, b"".join(axes)))
    check(len(rows) == 521, "fixture census")
    check(blobs[-1][16:] != blobs[-2][16:], "margin-preserving switch")
    data = {"graph.seg": image(frames), "unused-f.seg": image(changed),
            "joint.bin": b"TLJDM001" + pack("<I", len(frames)) + b"".join(blobs),
            "direct.tsv": HEADER + b"".join(rows)}
    reasons = []
    for name, body, error in negative():
        file = "bad-" + name + ".seg"
        data[file] = body
        reasons.append(file + "\t" + error + "\n")
    data["refusals.tsv"] = "".join(reasons).encode("ascii")
    return data


if __name__ == "__main__":
    target, = sys.argv[1:]
    out = Path(target)
    data = prepare()
    out.mkdir(mode=0o700)
    for name, payload in data.items():
        with (out / name).open("xb") as stream:
            stream.write(payload)
