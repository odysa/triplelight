"""Create tiny ground truth and validate rank pages against pinned factor bytes."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import json
import struct

from resources import identity
from prepare import history

BASE = Path(__file__).resolve().parent
MAX = 2**64 - 1
WIDTH = 127
TRIPLE = struct.Struct("<QQQ")
HEADER = struct.Struct("<QQQQ")
WORD = struct.Struct("<Q")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def describe(data):
    return {"bytes": len(data), "sha256": sha256(data).hexdigest()}


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, indent=2, sort_keys=True)
        out.write("\n")


def offsets(count):
    return [0, 1, 1023, count // 2, count - 68, count, MAX]


def generate():
    """Independent nested-loop oracle for a single small incoming star."""
    rows = []
    for center, a, b in [(2, 34, 33), (5, 5, 8), (11, 1, 0), (MAX, 0, 4)]:
        rows.extend((i, 106, center) for i in range(1, a+1))
        rows.extend((i, 279, center) for i in range(1, b+1))
    rows.sort()
    raw = b"".join(TRIPLE.pack(*r) for r in rows)
    factors = defaultdict(lambda: ([], []))
    for s, p, o in rows:
        factors[o][int(p == 279)].append(s)
    cert = bytearray()
    products = []
    entries = 0
    for c, (a, b) in sorted(factors.items()):
        if a and b:
            cert.extend(HEADER.pack(c, len(a), len(b), 0))
            cert.extend(b"".join(WORD.pack(x) for x in a + b))
            entries += len(a) + len(b)
            products.append(len(a)*len(b))
    answer = sorted((o, l, r) for l, p, o in rows for r, q, t in rows
                    if p == 106 and q == 279 and o == t)
    pages = [b"".join(TRIPLE.pack(l, c, r) for c, l, r in answer[k:k + WIDTH])
             for k in offsets(len(answer))]
    case = dict(source=describe(raw), rows=len(rows), predicates=[106, 279], shape="in_star",
                count=len(answer), centers=len(products), largest=max(products), entries=entries,
                offsets=offsets(len(answer)), certificate=describe(cert), pages=list(map(describe, pages)))
    return case, raw, bytes(cert), pages


def cases():
    pins = read(BASE / "pins.json")
    toy, raw, *_ = generate()
    need(describe(raw)["sha256"] == history()["fixture"], "toy changed")
    return {**pins, "toy": toy}


def prove_certificate(file, case):
    """Reconstruct seven small pages from an exact prior-certified factorization."""
    need(identity(file) == case["certificate"], "certificate SHA-256 or length")
    pages = [bytearray() for _ in case["offsets"]]
    answer = entries = centers = largest = 0
    previous = -1
    with file.open("rb") as f:
        size = case["certificate"]["bytes"]
        while f.tell() < size:
            c, a, b, reserved = HEADER.unpack(f.read(32))
            need(c > previous and a and b and reserved == 0, "bad center")
            previous = c
            start = f.tell()
            end = start + 8*(a+b)
            need(end <= size, "truncated leaves")
            for k, offset in enumerate(case["offsets"]):
                for rank in range(max(0, offset-answer), min(a*b, offset+WIDTH-answer)):
                    i, j = divmod(rank, b)
                    f.seek(start + 8*i)
                    left, = WORD.unpack(f.read(8))
                    f.seek(start + 8*(a+j))
                    right, = WORD.unpack(f.read(8))
                    pages[k].extend(TRIPLE.pack(left, c, right))
            f.seek(end)
            centers += 1
            largest = max(largest, a*b)
            entries += a+b
            answer += a*b
    need((answer, centers, largest, entries) ==
         tuple(case[k] for k in ("count", "centers", "largest", "entries")), "factor statistics")
    need(list(map(describe, pages)) == case["pages"], "rank reconstruction differs from page pins")
    return {"certificate": case["certificate"], "derived_pages": case["pages"]}


def toy_source(out):
    target = out / "toy.spo"
    case, raw, *_ = generate()
    with target.open("xb") as dest:
        dest.write(raw)
    need(identity(target) == case["source"] and case["source"]["sha256"] == history()["fixture"],
         "unexpected toy source")
    return target
