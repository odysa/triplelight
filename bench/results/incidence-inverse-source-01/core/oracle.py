"""Small independent reference. Optional second stage uses only synthetic lanes."""

from itertools import permutations
from math import ceil
from pathlib import Path
from random import Random
import importlib
import io
import json
import os
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
kit = importlib.import_module("kit")
budget = kit.budget


def components(p):
    used = set()
    for first in range(len(p)):
        if first in used:
            continue
        part = []
        x = first
        while x not in used:
            used.add(x)
            part.append(x)
            x = p[x]
        assert x == first
        yield part


def representatives(long, width):
    # Simple augmenting paths, no level graph, only for tiny instances.
    owner = {}

    def claim(i, seen):
        for v in long[i][:width]:
            g = v // width
            if g in seen:
                continue
            seen.add(g)
            if g not in owner or claim(owner[g][0], seen):
                owner[g] = (i, v)
                return True
        return False

    for i in range(len(long)):
        assert claim(i, set())
    return sorted(v for i, v in owner.values())


def expected(p, t, picks, off=0, b=9):
    long = [c for c in components(p) if len(c) > t]
    if picks:
        assert len(picks) == len(long) and len({x // (t + 1) for x in picks}) == len(
            picks
        )
        assert all(len(set(c).intersection(picks)) == 1 for c in long)
    step = dict(zip(picks, picks[1:] + picks[:1]))
    g = [step.get(v, v) for v in p]
    prev = {}
    proof = {}
    amounts = []
    seen_pages = {4096: [], 16384: []}
    for path in components(g):
        k = len(path)
        for i in range(0, k, t):
            run = path[i : i + t]
            if k > t:
                prev[path[(i + len(run)) % k]] = run[0]
            for x in run:
                proof[p[x]] = run
            amounts.append(len(run))
            for size, ledger in seen_pages.items():
                pages = set()
                for x in run:
                    pages.add((off * 8 + x * b) // (8 * size))
                    pages.add((off * 8 + (x + 1) * b - 1) // (8 * size))
                ledger.extend([len(pages)] * len(run))
    if picks:
        assert len(prev) == ceil(sum(map(len, long)) / t)
    counts = dict(
        segments=len(amounts),
        worst=max(amounts),
        checked=sum(d * d for d in amounts),
        trusted=sum(d * min(d, t - 1) for d in amounts),
        landmarks=len(prev),
        pivots=len(picks),
        stride=t,
    )
    for size, w in seen_pages.items():
        counts[f"residual_pages_{size}"] = sum(w)
        counts[f"peak_{size}"] = max(w)
    return step, prev, proof, counts


def finite(p, t):
    long = [c for c in components(p) if len(c) > t]
    pivots = representatives(long, t + 1) if len(long) > 1 else []
    sigma, prev, parts, counts = expected(p, t, pivots)
    n = len(p)
    assert len(prev) <= ceil(n / t)
    for checked in [True, False]:
        total = 0
        recovered = {}
        for x in range(n - 1, -1, -1):
            current = sigma.get(x, x)
            hit = False
            seen = {}
            reads = 0
            while True:
                if current in prev and not hit:
                    hit = True
                    current = prev[current]
                if reads == t - 1 and not checked:
                    y = x
                else:
                    y = p[current]
                    reads += 1
                assert reads <= t and y not in seen and p[current] == y
                seen[y] = current
                if y == x:
                    break
                current = sigma.get(y, y)
            total += reads
            assert set(seen.values()) == set(parts[x])
            if x not in recovered:
                assert set(seen).isdisjoint(recovered)
                recovered.update(seen)
        assert all(recovered[v] == j for j, v in enumerate(p))
        assert total == counts["checked" if checked else "trusted"]


def partitions(n, t):
    best = [0]
    for length in range(1, n + 1):
        best.append(
            max(
                best[length - k] + (0 if k <= t else ceil(k / t))
                for k in range(1, length + 1)
            )
        )
        assert best[-1] == budget.control(length, t)


def words(values, width):
    # Consecutive LSB fields. Chunk before converting to avoid quadratic shifts.
    val = 0
    used = 0
    buf = bytearray()
    for v in values:
        assert 0 <= v < 1 << width
        val |= v << used
        used += width
        if used >= 64:
            buf.extend(struct.pack("<Q", val % (1 << 64)))
            val >>= 64
            used -= 64
    if used:
        buf.extend(struct.pack("<Q", val))
    return bytes(buf)


def encode(n, t, pivots, prev):
    if n <= 14:
        assert not pivots and not prev
        return b""
    labels = sorted(prev)
    rank = {x: i for i, x in enumerate(labels)}
    chunks = [struct.pack("<IIII", len(labels), t, len(pivots), min(pivots, default=0))]
    if pivots:
        by_group = {x // 15: 1 + x % 15 for x in pivots}
        chunk = words([by_group.get(i, 0) for i in range(ceil(n / 15))], 4)
        chunks.append(chunk)
        while len(chunk) > 8:
            chunk = words([int(x > 0) for (x,) in struct.iter_unpack("<Q", chunk)], 1)
            chunks.append(chunk)
    if labels:
        from bisect import bisect_left

        chunks.append(words([bisect_left(labels, x) for x in range(512, n, 512)], 16))
        high = [0] * (ceil(n / 16) + len(labels))
        for j, x in enumerate(labels):
            high[x // 16 + j] = 1
        chunks.append(words(high, 1))
        chunks.append(words([x % 16 for x in labels], 4))
        chunks.append(
            words([rank[prev[x]] for x in labels], (len(labels) - 1).bit_length())
        )
    blob = b"".join(chunks)
    assert len(blob) == sum(budget.chunks(n, len(labels), bool(pivots)).values())
    return blob


def fixture():
    rng = Random(1091)
    data = bytearray()
    directory = bytearray()
    expected_lanes = []
    # Whole predicates with one object and one unique subject per triple.
    for j, n in enumerate([7, 29, 44, 512, 1003]):
        b = 9
        q = ceil(n / 512)
        h = 0 if q == 1 else 2 * n
        start = len(data)
        p = 70 + j
        data += kit.FRAME.pack(
            b"TLRECT02",
            1,
            n,
            p,
            n,
            n,
            b"COARSE01",
            b"TLBLK001",
            73,
            b,
            1024,
            0,
            1,
            2,
            h,
        )
        for base in (1000, 1, 3000):
            data += struct.pack("<3Q", n, base, 65)
        data += struct.pack("<9Q", n, 0, 65, n, 1, 65, 0, 0, 0)
        if h:
            data += words([1 if x < 512 else 2 for x in range(n)], 2)
        for begin in range(0, n, 512):
            order = list(range(min(512, n - begin)))
            rng.shuffle(order)
            expected_lanes.append((len(order), b, len(data)))
            data += words(order, b)
        directory += kit.ENTRY.pack(p, n, start, len(data) - start)
    end = len(data)
    data += directory
    data += kit.FOOT.pack(b"TLCRS001", 5, 1595, end)
    source = io.BytesIO(data)
    found, first = kit.layout(source, len(data), 1595, 5)
    assert found == expected_lanes and first == [0, 1, 2, 3, 4, 6]
    return len(found)


def trials():
    count = 0
    for n in range(1, 8):
        for p in permutations(range(n)):
            for t in range(1, 5):
                finite(p, t)
                count += 1
    for t in range(1, 25):
        partitions(200, t)
    for page in (4096, 16384):
        for off in (0, 32, page - 8):
            for b in range(9, 20):
                n = 1 << min(b, 14)
                expect = sum(
                    (off * 8 + i * b - 1) // (8 * page) + 1 for i in range(1, n + 1)
                )
                assert kit.scan4(n, b, off, page) == expect
    rng = Random(1091)
    for cap in range(1, 47):
        for prefix in range(1, 146):
            cost = prefix if prefix < cap else cap - 1 + cap
            assert cap * cost <= (2 * cap - 1) * min(prefix, cap)
    special = 0
    for n in (13, 14, 15, 29, 45, 133, 511, 512, 513, 1031):
        for _ in range(8):
            a = list(range(n))
            rng.shuffle(a)
            finite(a, 14)
            special += 1
    return dict(
        cases=count,
        random_cases=special,
        partition_bounds=4800,
        prefix_page_counts=66,
        guard_checks=46 * 145,
        synthetic_lanes=fixture(),
    )


def external(exe, out):
    # Real Rust codec crossed with independently recomputed bytes and costs.
    os.umask(0o077)
    out.mkdir()
    rng = Random(1091)
    cases = []
    for n in [1, 14, 15, 16, 29, 45, 511, 512, 513, 1024, 4097, 31000]:
        x = list(range(n))
        rng.shuffle(x)
        cases.append(x)
        y = list(range(n))
        for j in range(0, n, 15):
            part = y[j : j + 15]
            y[j : j + 15] = part[1:] + part[:1]
        cases.append(y)
    z = list(range(42000))
    for j in (0, 41002):
        z[j : j + 15] = z[j + 1 : j + 15] + [j]
    cases.append(z)
    results = {}
    for mode in kit.MODES:
        with (
            kit.worker(exe, mode, out / (mode + ".err")) as encode_worker,
            kit.worker(exe, "audit", out / (mode + "-audit.err")) as audit_worker,
            kit.worker(exe, "point", out / (mode + "-points.err")) as point_worker,
        ):
            checks = 0
            for p in cases:
                n = len(p)
                off = 4088
                b = 19
                lane = n, b, off
                data = words(p, b)
                got = kit.send(encode_worker, lane, data)
                payload = encode_worker.stdout.read(got["words"] * 8)
                pivots = []
                if got["pivots"]:
                    for i in range(ceil(n / 15)):
                        val = (payload[16 + i // 2] >> (4 * (i % 2))) & 15
                        if val:
                            pivots.append(15 * i + val - 1)
                t = got["stride"]
                sigma, prev, parts, counts = expected(p, t, pivots, off, b)
                assert set(sigma) == set(pivots)
                assert len(parts) == n
                assert payload == encode(n, t, pivots, prev)
                st = kit.send(audit_worker, lane, data, payload)
                assert all(st[k] == v for k, v in counts.items())
                for target in sorted({0, n // 3, n - 1}):
                    record = kit.send(point_worker, lane, data, payload, target)
                    assert p[record["segments"]] == target and record["worst"] == len(
                        parts[target]
                    )
                    checks += 1
            # Preserve a deterministic negative receipt for one malformed pointer.
            bad = bytearray(payload)
            bad[-1] ^= 1
            script = kit.JOB.pack(*lane, len(bad) // 8, 0) + data + bad + bytes(8)
            with (out / (mode + "-invalid.err")).open("xb") as err:
                process = subprocess.run(
                    [str(exe), "audit"],
                    input=script,
                    stderr=err,
                    stdout=subprocess.PIPE,
                )
                assert process.returncode != 0 and not process.stdout
        results[mode] = dict(
            lanes=len(cases), points=checks, invalid_exit=process.returncode
        )
    (out / "passed.json").write_text(
        json.dumps(dict(results=results, exe=kit.digest(exe)), indent=2) + "\n"
    )


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 3):
        raise SystemExit("usage: oracle.py [WORKER FRESH_TOY_OUTPUT]")
    if len(sys.argv) == 3:
        external(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
    print(json.dumps(trials(), sort_keys=True, indent=2))
