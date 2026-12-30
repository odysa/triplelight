"""Independent literal oracle. No SEG, HELD, reader or source image needed."""

from bisect import bisect_left
from itertools import accumulate
from pathlib import Path
import hashlib
import json
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import charge, need, packed

IRI, B, L = 1 << 60, 2 << 60, 3 << 60
LAST = (1 << 29) - 1
ONES = (1 << 64) - 1
HEADER = "i p n g source axes hot mode b R hist_max anchors residual frame_max"


def cases():
    # Inclusive ordinal limits, mixed tags, all cold alphabet boundaries,
    # repeated subjects, empty internal groups and zero-width code words.
    return [
        ("F", 9, 64, [(IRI, L + LAST)]),
        ("H", 9, 64, [(IRI + i, IRI + (i % 4)) for i in range(550)]),
        ("I", 9, 64, [(B + i // 7, L + (i * 31) % 135) for i in range(1133)]),
        ("F", 9, 64, [(IRI + i, IRI + (i * 71) % 757) for i in range(1589)]),
        (
            "H",
            10,
            64,
            [
                (IRI + i, IRI + (i % 3 if i < 1507 else (i * 31) % 237))
                for i in range(4947)
            ],
        ),
        ("I", 10, 128, [(IRI + i, IRI + ((i * 17) % 269)) for i in range(3403)]),
        ("I", 9, 64, [(IRI + i, IRI + i // 512) for i in range(1540)]),
        (
            "I",
            9,
            64,
            [(IRI + i, IRI + (i + 1 if i % 128 == 0 else 0)) for i in range(35551)],
        ),
        ("I", 9, 256, [(IRI + i, IRI + ((i * 733) % 33013)) for i in range(33013)]),
        (
            "I",
            9,
            64,
            [
                (s, o)
                for s in (IRI, B, B + LAST)
                for o in (IRI, IRI + LAST, B, L, L + LAST)
            ],
        ),
        ("F", 9, 64, [(IRI + LAST, L), (B, L), (B + LAST, IRI)]),
    ]


def words(*items):
    return struct.pack(f"<{len(items)}Q", *items)


class Bits:
    def __init__(self):
        self.result = bytearray()
        self.length = self.stash = self.width = 0

    def put(self, v, n):
        need(v >= 0 and v.bit_length() <= n, "invalid field")
        self.stash |= v << self.width
        self.length += n
        self.width += n
        while self.width >= 8:
            self.result.append(self.stash & 255)
            self.stash >>= 8
            self.width -= 8

    def finish(self):
        if self.width:
            self.result.append(self.stash)
        return bytes(self.result) + bytes(packed(self.length) - len(self.result))


def vector(seq, width):
    bits = Bits()
    for v in seq:
        bits.put(v, width)
    return bits.finish()


def column(items):
    # Enumerate complete candidate byte strings instead of reusing the
    # extremum/profile pass used by the Rust implementation.
    n = len(items)
    if n > 1 and all(v == items[0] + i for i, v in enumerate(items)):
        return words(n, items[0], 65)
    base = min(items)
    width = (max(items) - base).bit_length()
    best = words(n, base, width) + vector((v - base for v in items), width)
    for exponent in range(6, 11):
        chunk = 1 << exponent
        directory = bytearray()
        payload = bytearray()
        for start in range(0, n, chunk):
            raw = items[start : start + chunk]
            delta = [v - i for i, v in enumerate(raw)]
            width = (max(raw) - min(raw)).bit_length()
            line = (max(delta) - min(delta)).bit_length()
            step = int(min(delta) >= 0 and line < width)
            subset = delta if step else raw
            origin = min(subset)
            width = min(line, width) if step else width
            meta = (len(payload) // 8) << 8 | step << 7 | width
            directory.extend(words(origin, meta))
            payload.extend(vector((v - origin for v in subset), width))
        variant = words(n, len(payload) // 8, 128 + exponent) + directory + payload
        if len(variant) < len(best):
            best = variant
    return best


def frame(index, mode, b, R, rows):
    p = IRI + index
    n = len(rows)
    objects = sorted({o for _, o in rows})
    g = len(objects)
    block = 1 << b
    q = 1 + ((n - 1) >> b)
    letter = {o: x for x, o in enumerate(objects)}
    labels = [letter[o] for s, o in rows]
    posts = [[] for _ in objects]
    for i, x in enumerate(labels):
        posts[x].append(i)
    ends = list(accumulate(map(len, posts)))
    leaders = sorted(sorted(range(g), key=lambda x: (-len(posts[x]), x))[:3])
    hot = sum(len(posts[x]) for x in leaders)
    h = Bits()
    walk = bytearray()
    for x, post in enumerate(posts):
        if x and x % R == 0:
            walk.extend(words(h.length))
        d = len(post)
        values = (
            [i // block for i in post]
            if d < q
            else [bisect_left(post, j * block) for j in range(1, q)]
        )
        if not values:
            continue
        cap = max(d, q - 1)
        lo = (cap // len(values)).bit_length() - 1
        upper = 0
        for k, v in enumerate(values):
            upper += 1 << (k + (v >> lo))
            h.put(v % (1 << lo), lo)
        h.put(upper, len(values) + (cap >> lo))
    hist = h.finish()
    axes = b"".join(column(a) for a in ([s for s, _ in rows], ends, objects))
    unit = 65 if g > 1 else 0
    prefix = (
        b"TLRECT02"
        + words(1, n, p, n, g)
        + b"COARSE01TLBLK001"
        + words(ord(mode), b, R, *leaders, *([ONES] * (3 - len(leaders))), h.length)
        + axes
        + words(g, 0, unit, g, 1, unit, 0, 0, 0)
    )
    samples = tail = b""
    if mode == "F":
        main = vector(labels, (g - 1).bit_length())
    elif mode == "H":
        root = [1 + leaders.index(x) if x in leaders else 0 for x in labels]
        main = vector(root, 2)
        tail = vector(
            (x - bisect_left(leaders, x) for x in labels if x not in leaders),
            (g - 4).bit_length(),
        )
        samples = vector((root[: j * block].count(0) for j in range(1, q)), 32)
    else:
        # Concatenate posting rows by object and stable-sort by high slot
        # bits. The native algorithm sorts each block by label instead.
        combined = [i for posting in posts for i in posting]
        main = vector(
            (i % block for i in sorted(combined, key=lambda t: t // block)), b
        )
        local = [sorted(labels[j * block : (j + 1) * block]) for j in range(q)]
        samples = vector(
            (bisect_left(slab, x) for x in range(R, g, R) for slab in local), b + 1
        )
    data = prefix + hist + walk + samples + main + tail
    plan = [
        index,
        p,
        n,
        g,
        0,
        len(axes),
        hot,
        mode,
        b,
        R,
        len(hist),
        len(walk) + len(samples),
        len(main) + len(tail),
        len(data),
    ]
    budget = charge(n, g, len(hist), len(samples), b, mode)
    record = [
        index,
        p,
        n,
        g,
        len(axes),
        mode,
        b,
        R,
        h.length,
        len(walk),
        len(samples),
        len(main),
        len(tail),
        len(data),
        budget,
    ]
    return data, plan, record


def text(rows):
    return "".join("\t".join(map(str, row)) + "\n" for row in rows).encode("ascii")


def fixture():
    plan = [HEADER.split()]
    report = []
    output = bytearray()
    pso = bytearray()
    ordered = bytearray()
    directory = bytearray()
    for i, (mode, b, r, pairs) in enumerate(cases()):
        p = IRI + i
        rows = sorted(set(pairs))
        data, line, record = frame(i, mode, b, r, rows)
        directory.extend(words(p, len(rows), len(output), len(data)))
        output.extend(data)
        plan.append(line)
        report.append(record)
        raw = b"".join(words(p, s, o) for s, o in rows)
        pso.extend(raw)
        ordered.extend(words(p, len(rows), 1))
        ordered.extend(
            b"".join(words(p, o, s) for o, s in sorted((v, u) for u, v in rows))
        )
        ordered.extend(words(p, len(rows), 0) + raw)
    footer = b"TLCRS001" + words(len(report), len(pso) // 24, len(output))
    return (
        text(plan),
        text(report),
        bytes(output + directory + footer),
        bytes(pso),
        bytes(ordered),
    )


def native(writer, audit, out):
    out.mkdir()
    spec, receipt, wire, feed, ordered = fixture()
    n = len(feed) // 24
    target = out / "mini.coarse"

    def call(exe, args, body):
        return subprocess.run([exe, *args], input=body, capture_output=True)

    def args(dest, count=n, cap=len(wire)):
        return [str(count), str(dest), str(cap)]

    made = call(writer, args(target), feed)
    need(
        made.returncode == 0 and made.stdout == receipt and target.read_bytes() == wire,
        ("direct bytes", made.stderr[:300]),
    )
    expected = dict(rows=n, bytes=len(wire), frames=len(cases()), slots=0)
    need(
        made.stderr == (json.dumps(expected, separators=(",", ":")) + "\n").encode(),
        "summary",
    )
    check = call(audit, ["audit", target], b"")
    need(
        check.returncode == 0 and not check.stderr and check.stdout == ordered,
        "PSO/POS differential",
    )
    (out / "writer.tsv").write_bytes(made.stdout)
    (out / "summary.json").write_bytes(made.stderr)
    errors = {}
    bad = out / "rejected.coarse"

    def reject(name, body, arguments=None):
        result = call(writer, arguments or args(bad), body)
        need(
            result.returncode == 1
            and b"panic" not in result.stderr
            and result.stderr
            and not bad.exists(),
            ("false admission", name),
        )
        errors[name] = result.stderr.decode().strip()

    reject("existing", feed, args(target))
    reject("truncated", feed[:-1])
    reject("trailing", feed + bytes(1))
    reject("short_count", feed, args(bad, n - 1))
    reject("long_count", feed, args(bad, n + 1))
    reject("short_cap", feed, args(bad, n, len(wire) - 1))
    reject("duplicate", feed[:48] + feed[24:48] + feed[72:])
    reject("unordered", feed[:24] + feed[48:72] + feed[24:48] + feed[72:])
    for name, index, value in [
        ("wrong_predicate", 0, IRI + 1),
        ("untagged", 0, 0),
        ("bad_subject", 1, L),
        ("wide_subject", 1, IRI + (1 << 29)),
        ("wide_object", 2, L + (1 << 29)),
        ("invalid_object", 2, 4 << 60),
        ("blank_predicate", 0, B),
    ]:
        reject(name, feed[: 8 * index] + words(value) + feed[8 * index + 8 :])
    idx = (550 * 3 + 1) * 8
    reject("axis_quota", feed[:idx] + words(B + LAST) + feed[idx + 8 :])
    need("Auto column exceeds axis budget" in errors["axis_quota"], "axis guard")
    reject("dense_rank", feed[:40] + words(IRI + 4) + feed[48:])
    need("dense key count" in errors["dense_rank"], "rank guard")
    changed = out / "valid-substitution.coarse"
    mutation = call(writer, args(changed), feed[:16] + words(L + LAST - 1) + feed[24:])
    need(
        mutation.returncode == 0
        and mutation.stdout == receipt
        and changed.read_bytes() != wire,
        "shape-preserving mutation must be rejected by outer hash",
    )
    need(
        target.read_bytes() == wire and not list(out.glob(".rect-*.tmp")),
        "target changed or temp leaked",
    )
    (out / "rejections.json").write_text(
        json.dumps(errors, indent=2, sort_keys=True) + "\n"
    )
    pins = {
        k: hashlib.sha256(v).hexdigest()
        for k, v in dict(
            geometry=spec, receipt=receipt, image=wire, feed=feed, ordered=ordered
        ).items()
    }
    return dict(
        **expected, sha256=pins, rejected=len(errors), independent_hash_required=True
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--plan"]:
        sys.stdout.buffer.write(fixture()[0])
    elif len(sys.argv) == 4:
        print(json.dumps(native(*map(Path, sys.argv[1:])), indent=2, sort_keys=True))
    else:
        raise SystemExit("fixture.py --plan | fixture.py WRITER AUDIT FRESH_DIRECTORY")
