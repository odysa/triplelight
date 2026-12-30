"""Compare bounded byte-addressed reads of mini.coarse with the original tiny edge sets."""

from collections import defaultdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from access import Reader, star
from wire import Image, check
from fixtures import examples


def verify(fd):
    stats = {}
    for p, mode, b, r, edges in examples():
        rows = sorted(set(edges))
        reverse = sorted(rows, key=lambda e: e[::-1])
        posts = defaultdict(list)
        for i, (_, o) in enumerate(rows):
            posts[o].append(i)
        objects = sorted(posts)
        n = len(rows)
        boundaries = [0, n // 2, n - 1, (1 << b) - 1, 1 << b, (1 << b) + 1, r - 1, r, r + 1]
        for i in sorted({k for k in boundaries if k < n}):
            for order, ref in (("pso", rows), ("pos", reverse)):
                meter = Image(fd)
                a = Reader(meter, p)
                check((a.mode, a.b, a.r, a.n) == (mode, b, r, n), "fixture geometry")
                s, o = ref[i]
                check(a.at(order, i) == (s, p, o), "ordinal differs from literal rows")
                bill = meter.report()
                rec = stats.setdefault(
                    mode + "_" + order, dict(n=0, bytes_max=0, pages_4k_max=0, pages_16k_max=0)
                )
                rec["n"] += 1
                for name, z in (
                    ("bytes_max", meter.total),
                    ("pages_4k_max", bill["4096"]["distinct"]),
                    ("pages_16k_max", bill["16384"]["distinct"]),
                ):
                    rec[name] = max(rec[name], z)
            a = Reader(Image(fd), p)
            s, o = rows[i]
            x = objects.index(o)
            k = posts[o].index(i)
            check(a.rank(x, i) == k and a.select(x, k) == i and a.member(s, o), "inverse or membership")
            check(
                star(a, a, o, i, i + 1, k) == dict(count=len(posts[o]), answer=(s, o, s)),
                "star address",
            )
    return stats


if __name__ == "__main__":
    path = Path(sys.argv[1])
    check(path.is_file() and path.stat().st_size <= 2 << 20, "miniature fixture only")
    with path.open("rb", buffering=0) as f:
        print(json.dumps(verify(f.fileno()), sort_keys=True))
