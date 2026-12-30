"""Fresh tiny images crossing many 4 KiB cuts. Direct arrays supply the answers."""

from bisect import bisect_left
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from registry import compact, probes, require, schedule, wire
import grid
import probe
from measure import cost

import tests as writer

require(Path(writer.__file__) == schedule.COARSE / "access/tests.py", "writer")


def cases():
    def skew(i):
        if i < 135:
            return i
        if i < 4096:
            return 2
        return (i * 17 + i // 700) % 131 if i % 4 else 3

    def make(f, n):
        return [(2 * i + 5, 10 * f(i) + 3) for i in range(n)]

    yield 10, make(lambda i: (i * 29 + i // 53) % 137, 32789), "F", True, 14
    yield 20, make(skew, 33239), "H", True, 14
    yield 30, make(lambda i: i % 4, 4103), "H", False, 11
    yield 40, make(lambda i: 0, 1027), "F", False, 9
    yield 50, [(i // 7, i % 7) for i in range(2099)], "F", True, 10


def trials(p, data, b):
    n = len(data)
    labels = sorted({o for _, o in data})
    index = {o: [] for o in labels}
    for i, (_, o) in enumerate(data):
        index[o].append(i)
    order = [i for o in labels for i in index[o]]
    for i in sorted({0, n - 1, n // 3, 1 << b, (1 << b) - 1, n // 2}):
        s, o = data[order[i]]
        yield "pos", [i], (s, p, o)
        s, o = data[i]
        yield "pso", [i], (s, p, o)
    for x in sorted(
        {
            0,
            1 % len(labels),
            2 % len(labels),
            3 % len(labels),
            len(labels) - 1,
            len(labels) // 2,
        }
    ):
        o = labels[x]
        post = index[o]
        for k in sorted({0, len(post) - 1, len(post) // 2, len(post) // 3}):
            yield "select", [x, k], post[k]
            i = post[k]
            a, z = max(0, i - 63), min(n, i + 64)
            active = [slot for slot in post if a <= slot < z]
            yield "member_hit", [data[i][0], o], True
            yield "count_hit", [o, a, z], len(active)
            total = len(active) * len(post)
            j = total // 2
            u, v = divmod(j, len(post))
            answer = (data[active[u]][0], o, data[post[v]][0])
            yield "star_hit", [o, a, z, j], dict(count=total, answer=answer)
            yield "star_past", [o, a, z, total], dict(count=total, answer=None)
        for i in sorted({0, 1, n, n - 1, n // 2, n // 3, (1 << b) - 1, 1 << b, 1 + (1 << b)}):
            yield "rank_before", [x, i], bisect_left(post, i)


class Audit:
    def __init__(self):
        self.original = wire.pread
        self.reads = []

    def read(self, fd, n, start):
        raw = self.original(fd, n, start)
        self.reads.append((fd, start, len(raw)))
        return raw

    def verify(self, measured):
        pages = []
        for scale in (4096, 16384):
            pages.append(
                len(
                    {
                        (f, page)
                        for f, start, n in self.reads
                        for page in range(start // scale, (start + n - 1) // scale + 1)
                    }
                )
            )
        require(
            (sum(n for _, _, n in self.reads), *pages, len(self.reads)) == measured,
            "independent byte and page count",
        )
        self.reads.clear()


def laws():
    brackets = masks = 0
    for d in range(1, 261):
        for prefix in range(64):
            a = grid.frame_start(0, prefix)
            b = grid.frame_start(1, prefix + d)
            axis = grid.Grid(None, a, b, d)
            sample = [axis.ordinal(i) for i in range(axis.c)]
            require(sample[0] == 0 and sample[-1] == d - 1, "endpoints")
            require(all(0 <= y - x <= 64 for x, y in zip(sample, sample[1:])), "spacing")
            for k in {0, 1, d // 2, d - 1, d}:
                require(axis.index(k) == bisect_left(sample, k), "inverse sample")
                brackets += 1
    for w in range(30):
        maximum = (1 << w) - 1
        labels = [(i * 97) & maximum if i % 5 else maximum for i in range(709)]
        payload = writer.vector(labels, w)

        class Lane:
            at = 4090

            def slice(self, bit, width):
                return payload[bit // 8 : (bit + width + 7) // 8]

        for a, b in [(0, 709), (3, 8), (1, 2), (15, 576)]:
            matches = [i for i in range(a, b) if labels[i] == maximum]
            want = sum(1 << ((i - a) * max(1, w)) for i in matches)
            require(probe.mask(Lane(), w, a, b, maximum) == want, "equality mask")
            for j in {0, len(matches) - 1, len(matches) // 2} if matches else ():
                answer = probe.pick(Lane(), w, maximum, a, b, j, len(matches))
                require(answer == matches[j], "directional field")
            masks += 1
    return dict(brackets=brackets, masks=masks)


def main(folder):
    frames = list(cases())
    raw = writer.image(frames)
    sig = sha256(raw).digest()
    rows = [
        dict(p=p, n=len(data), g=len(set(o for _, o in data)), mode=mode, b=b, R=64)
        for p, data, mode, paged, b in frames
    ]
    totals = {name: Counter() for name in ("coarse", "point", "window", "grid", "large")}
    trials_n = 0
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        source = Path(tmp) / "tiny"
        path = Path(tmp) / "grid"
        source.write_bytes(raw)
        with source.open("rb") as f:
            bill = grid.build(f.fileno(), rows, sig, path)
            audit = Audit()
            with path.open("rb") as g, patch.object(wire, "pread", audit.read):
                side = (g.fileno(), sig)
                for row, (p, data, mode, _, b) in zip(rows, frames, strict=True):
                    for op, args, truth in trials(p, data, b):
                        trials_n += 1
                        for method, total in totals.items():
                            if method == "coarse":
                                found = probes.attempt(
                                    f.fileno(), "coarse", row, None, op, args
                                )
                            else:
                                found = probe.attempt(
                                    f.fileno(), row, None, op, args, method, side
                                )
                            require(
                                "value" in found and compact(found["value"]) == compact(truth),
                                f"{method} p={p} {op}{args}: expected {truth}, found {found}",
                            )
                            v = cost(found)
                            audit.verify(v)
                            total.update(dict(calls=v[3], bytes=v[0], pages=v[1]))
                # Reading a bound sample from an unbound sidecar must fail closed.
                bad = probe.attempt(
                    f.fileno(), rows[0], None, "pos", [0], "grid", (g.fileno(), bytes(32))
                )
                require("error" in bad and "grid version" in bad["error"], "bad binding")
    print(
        json.dumps(
            dict(checks=trials_n, image=len(raw), build=bill, totals=totals, laws=laws()),
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
