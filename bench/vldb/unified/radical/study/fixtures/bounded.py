"""Independent owner-run reconstruction, envelope check and feed collision."""

from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import native_budget


def invoke(*args, refusal=False):
    run = subprocess.run(
        list(map(str, args)),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=45,
    )
    if (run.returncode != 0) != refusal or run.returncode < 0:
        raise ValueError((args, run.returncode, run.stdout, run.stderr))
    if refusal:
        if "receipt_match=1" in run.stdout or "verified=1" in run.stdout:
            raise ValueError("refused invocation emitted success")
        return run.stderr
    return run.stdout


def fields(*args):
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", invoke(*args))}


def dump(path, rows):
    with path.open("xb") as stream:
        for row in rows:
            stream.write(struct.pack("<3Q", *row))
    return path


def geometry(data, cap):
    """Construct posting ranges from scratch using explicit subject sets."""
    stars = defaultdict(set)
    for s, p, o in data:
        stars[s].add((p, o))
    postings = defaultdict(list)
    giant = set()
    for i, s in enumerate(sorted(stars)):
        if len(stars[s]) > cap:
            giant.add(i)
        for key in stars[s]:
            postings[key].append(i)
    runs = []
    for support in postings.values():
        start = end = support[0]
        for rank in support[1:]:
            if rank != end + 1 or rank in giant or end in giant:
                runs.append((start, end))
                start = rank
            end = rank
        runs.append((start, end))
    return dict(
        rows=len(set(data)),
        subjects=len(stars),
        predicates=len({p for p, _ in postings}),
        labels=len(postings),
        heads=len(set(runs)),
        tokens=len(runs),
        span=max((j + 1 - i for i, j in runs), default=0),
        giants=len(giant),
    )


def check(cond, case):
    if not cond:
        raise ValueError(case)


def compare(args, root, label, cap, rows):
    data = sorted(set(rows))
    left = sorted(data + data[::7])
    grouped = sorted(data + data[::5], key=lambda t: t[1:] + t[:1])
    spo = dump(root / "spo", left)
    pos = dump(root / "pos", [(p, o, s) for s, p, o in grouped])
    canonical = dump(root / "canonical", grouped)
    a, b = root / "a", root / "b"
    a.write_text(invoke(args.census, "spo", spo, cap))
    b.write_text(invoke(args.census, "pos", pos))
    check(b.read_text() == invoke(args.census, "pos-spo", canonical), label)
    facts = native_budget.paired(a, b)
    expected = geometry(data, cap)
    check(all(facts[k] == v for k, v in expected.items()), (label, facts, expected))
    inventory = (
        native_budget.inventory(facts, 6 << 30)["wire_ceiling"]
        if data
        else native_budget.FRAMING
    )
    upper = [max(1, facts[k]) for k in ("rows", "subjects", "predicates")]
    normal = fields(args.scan, "wire-plan", cap, *upper)
    budget = fields(args.scan, "census-plan", cap, a, b)
    memory = normal["vector_ceiling"]
    check(budget == dict(vector_ceiling=memory, image_ceiling=inventory), label)
    check(inventory <= normal["image_ceiling"], label)
    plain = root / "plain"
    control = fields(
        args.prior or args.scan,
        "native-wire",
        "file",
        spo,
        cap,
        pos,
        plain,
        *upper,
        memory,
        normal["image_ceiling"],
    )
    for mode, path in (("native-bounded", pos), ("pair-bounded", canonical)):
        output = root / mode
        result = fields(
            args.scan, mode, "file", spo, cap, path, output, a, b, memory, inventory
        )
        check(output.read_bytes() == plain.read_bytes(), (label, mode))
        check(result["receipt_match"] == 1 and result["bytes"] <= inventory, label)
        check(
            result["bytes"] == output.stat().st_size
            and result["enforced_bytes"] == inventory,
            label,
        )
        for k in (
            *expected,
            "moved",
            "object_reads",
            "refills",
            "source",
            "pos_source",
            "lookup_bytes",
        ):
            if k in expected:
                check(result[k] == expected[k], (label, k))
            if k in control:
                check(control[k] == result[k], (label, k))
    if data:
        for mode, path in (("spo", spo), ("native-pos", pos), ("pos", canonical)):
            info = fields(
                args.replay, mode, root / "native-bounded", cap, 1 << 29, 1 << 27, path
            )
            check(info["verified"] == 1, (label, mode))
    for m, d in ((memory - 1, inventory), (memory, inventory - 1)):
        error = invoke(
            args.scan,
            "native-bounded",
            "file",
            root / "missing",
            cap,
            pos,
            root / "bad",
            a,
            b,
            m,
            d,
            refusal=True,
        )
        check(
            "insufficient native migration budget" in error
            and not (root / "bad").exists(),
            label,
        )
    if len(data) > 1:
        truncated = dump(root / "truncated", left[:-1])
        output = root / "partial"
        invoke(
            args.scan,
            "native-bounded",
            "file",
            truncated,
            cap,
            pos,
            output,
            a,
            b,
            memory,
            inventory,
            refusal=True,
        )
        check(not output.exists() or output.stat().st_size <= inventory, label)
    print(label, cap, len(data), normal["image_ceiling"], inventory, control["bytes"])


def collision(args, root):
    """Equal exact receipts and row counts do not certify identical relations."""
    first = [(1, 7, 10), (2, 7, 11)]
    second = [(1, 7, 11), (2, 7, 10)]
    left = dump(root / "first", first)
    other = dump(root / "second", second)
    right = dump(root / "pos", sorted((p, o, s) for s, p, o in second))
    initial = dump(root / "original", sorted((p, o, s) for s, p, o in first))
    cap = 2
    a, b = root / "a", root / "b"
    a.write_text(invoke(args.census, "spo", left, cap))
    b.write_text(invoke(args.census, "pos", initial))
    check(
        a.read_text() == invoke(args.census, "spo", other, cap), "SPO receipt changed"
    )
    check(b.read_text() == invoke(args.census, "pos", right), "POS receipt changed")
    image = root / "mixed"
    command = [
        args.scan,
        "native-bounded",
        "file",
        left,
        cap,
        right,
        image,
        a,
        b,
        1 << 27,
        1 << 25,
    ]
    check(fields(*command)["receipt_match"] == 1, "shape checks failed")
    # Both independent readers must agree on the candidate graph.
    for mode, path in (("native-pos", right), ("spo", other)):
        check(
            fields(args.replay, mode, image, cap, 1 << 27, 1 << 25, path)["verified"]
            == 1,
            mode,
        )
    invoke(args.replay, "spo", image, cap, 1 << 27, 1 << 25, left, refusal=True)
    before = image.read_bytes()
    invoke(*command, refusal=True)
    check(image.read_bytes() == before, "existing file changed")
    print("equal census, authoritative POS replayed, independent SPO rejected")


def fixtures():
    top = 2**64 - 1
    yield "empty", 4, []
    yield "zero", 1, [(0, 0, 0)]
    yield "extreme", 1, [(top, top, 0), (0, 0, top), (top, 0, 0), (0, top, top)]
    for cap in (1, 8, 23, 65536):
        yield (
            "mixed",
            cap,
            [
                (11 * s, p, top - o if o % 2 else o)
                for s in range(35)
                for p in (0, 32, top)
                for o in range(17)
                if (s * 7 + p * 3 + o) % 17 < 3 or s == 18 or s < o and s + 4 >= o
            ],
        )
    yield "singletons", 65536, [(s, s % 29, s) for s in range(973)]
    yield "long", 32, [(s, p, p * 7) for s in range(4097) for p in range(4)]
    yield "wide", 1024, [(0, i % 5, i if i % 2 else top - i) for i in range(131103)]


def coupled_maximum():
    """No-census paper bound for the fixed WD stress dimensions only."""
    dimensions = native_budget.stress()
    envelope = native_budget.inventory(dimensions, 6 << 30, worst=True)
    n, s, high = (dimensions[k] for k in ("rows", "subjects", "heads"))
    pack = native_budget.packed

    def owners(h):
        return 2 * pack(h, s - 1) + pack(h + 1, n) + pack(h, high - 1)

    def labels(gap):
        d = n - gap
        return 16 * d + pack(d + 1, gap) + pack(d, d - 1)

    extra = 4 * 8
    fixed = (
        envelope["wire_ceiling"]
        - owners(high)
        - 16 * n
        - pack(n + 1, n)
        - pack(n, n - 1)
        + owners(s)
        + extra
    )
    charge, gap = max(
        (labels(m), m) for m in [0] + [1 << k for k in range(n.bit_length())] if m < n
    )
    check((charge + fixed, gap) == (36_195_873_765, 8_388_608), "coupled envelope")
    print("fixed WD stress bound", fixed + charge, "maximizing offset gap", gap)


def main():
    p = ArgumentParser(description=__doc__)
    for k in ("scan", "census", "replay"):
        p.add_argument(k, type=Path)
    p.add_argument("--prior", type=Path)
    args = p.parse_args()
    coupled_maximum()
    for name, cap, data in fixtures():
        with tempfile.TemporaryDirectory() as folder:
            compare(args, Path(folder), name, cap, data)
    with tempfile.TemporaryDirectory() as folder:
        collision(args, Path(folder))


if __name__ == "__main__":
    main()
