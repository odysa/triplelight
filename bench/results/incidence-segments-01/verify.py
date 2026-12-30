"""Exercise a compiled experimental reader on small, independently checked triples."""

import itertools
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROW = struct.Struct("<QQQ")
EXTENT = struct.Struct("<QQQQ")
FRAME = struct.Struct("<8sQQQQQQ")
FOOTER = struct.Struct("<8sQQQ")
MAX = (1 << 64) - 1
P = (1 << 60) + 106
Q = (1 << 60) + 279
LIMITS = ("--limits", 300_000_000, 3 << 30, 300_000_000)


def require(condition, why):
    if not condition:
        raise ValueError(why)


def encoded(rows):
    return b"".join(ROW.pack(*row) for row in rows)


def vector(rows, order):
    indices = ["PSO".index(c) for c in order]
    return encoded(sorted(tuple(row[i] for i in indices) for row in rows))


def graph():
    # Include equality, ties, signed-boundary IDs, holes and a single-row frame.
    return sorted(
        [(0, 0, MAX), (MAX, MAX, 0)]
        + [(P, i, (i * 13) % 23) for i in range(275)]
        + [(P, i, MAX) for i in range(0, 275, 7)]
        + [(Q, i | (2 << 60), (i * 3) % 36) for i in range(113)]
    )


class Test:
    def __init__(self, binary, root):
        self.binary = str(Path(binary).resolve(strict=True))
        self.root = root
        self.ok = self.rejected = 0

    def run(self, *args, data=b"", reject=False, stdout=subprocess.PIPE):
        proc = subprocess.run(
            [self.binary, *map(str, args)], cwd=self.root, stdout=stdout,
            stderr=subprocess.PIPE, input=data, timeout=30, check=False,
        )
        require(not list(self.root.glob(".rect-*.tmp")), "unpublished staging leak")
        if reject:
            require(proc.returncode == 1 and proc.stderr.startswith(b"Error: "),
                    ("expected ordinary refusal", args, proc.returncode, proc.stderr[:512]))
            self.rejected += 1
            return
        require(proc.returncode == 0, ("failed", args, proc.stderr[:512]))
        self.ok += 1
        if "segment" not in args:
            return proc.stdout
        info = json.loads(proc.stderr)
        require(info.pop("elapsed_ns") >= 0, "bad elapsed time")
        return proc.stdout, info

    def call(self, cmd, *args, n, k, size, data=b""):
        out, info = self.run(*LIMITS, "segment", cmd, *args, data=data)
        length = size.stat().st_size if isinstance(size, Path) else size
        order = args[-1] if cmd == "read" else "-"
        require(info == dict(ok=True, command=cmd, order=order, rows=n, predicates=k,
                             bytes=length), info)
        if cmd in ("build", "extract"):
            require(not out, "unexpected stdout")
        return out

    def refusal(self, *args, data=b"", limits=()):
        self.run(*limits, "segment", *args, data=data, reject=True)
        require(not (self.root / "rejected").exists(), "published rejected output")

    def check(self, file, rows):
        content = file.read_bytes()
        groups = [(p, list(items)) for p, items in itertools.groupby(rows, key=lambda row: row[0])]
        k = len(groups)
        stats = self.call("check", file, n=len(rows), k=k, size=file)
        start = len(content) - (k + 1) * EXTENT.size
        require(FOOTER.unpack_from(content, len(content) - 32)
                == (b"TLSEG001", k, len(rows), start), "wrong footer")
        at = 0
        for i, ((p, group), line) in enumerate(zip(groups, stats.splitlines(), strict=True)):
            m = json.loads(line)
            objects = len({o for _, _, o in group})
            length = m["length"]
            require(EXTENT.unpack_from(content, start + i * EXTENT.size)
                    == (p, len(group), at, length), "wrong extent")
            require(FRAME.unpack_from(content, at)
                    == (b"TLRECT02", 1, len(group), p, len(group), objects, 3),
                    "wrong nested header")
            require((m["predicate"], m["offset"], m["rows"], m["subject_memberships"],
                     m["object_memberships"]) == (str(p), at, len(group), len(group), objects),
                    "wrong role dimensions")
            require(m["subject_bytes"] + m["object_bytes"] + FRAME.size == length,
                    "side size mismatch")
            for side in ("subject", "object"):
                require(48 <= m[side + "_navigation"] <= m[side + "_bytes"] - 48,
                        "navigation cost mismatch")
            at += length
        require(at == start, "gap before directory")
        for order in ("PSO", "POS"):
            out = self.call("read", file, order, n=len(rows), k=k, size=len(rows) * ROW.size)
            require(out == vector(rows, order), ("wrong stream", order))
        return start

    def extract(self, file, rows):
        selected = [t for t in rows if t[0] in (P, Q)]
        subset = self.root / "subset.tl"
        self.call("extract", file, f"{Q},{P}", subset, n=len(selected), k=2, size=subset)
        raw = self.root / "control.spo"
        raw.write_bytes(vector(selected, "SPO"))
        canonical = self.root / "control.tl"
        self.run("build", "dual-ranked", raw, canonical, "auto")
        require(canonical.read_bytes() == subset.read_bytes(), "extraction differs from SPO build")
        for order in itertools.permutations("SPO"):
            name = "".join(order)
            output = self.root / f"rows-{name}"
            self.run("read", "direct", subset, name, output)
            require(output.read_bytes() == vector(selected, name), ("wrong extraction", name))
        calls = 0
        for right in (P, Q):
            answers = sorted((center, a, b) for p, a, center in rows if p == P
                             for q, b, other in rows if q == right and center == other)
            expected = [(a, c, b) for c, a, b in answers]
            offsets = [0, 1, 127, len(answers) // 2, len(answers) - 2, len(answers), MAX]
            out = self.root / str(right)
            out.mkdir()
            log = self.run("pair", subset, "in_star", P, right, "pages", out, 127, *offsets)
            require(f"answer={len(expected)}".encode() in log.splitlines()[2].split(b"\t"),
                    "count mismatch")
            for i, rank in enumerate(offsets):
                require((out / f"{i}.le").read_bytes() == encoded(expected[rank:rank + 127]),
                        ("wrong extracted page", right, rank))
                calls += 1
        return calls

    def negative(self, file, rows, start):
        data = encoded(rows)
        n = len(rows)
        source = file.read_bytes()
        # A sorted stream with different role assignments is indistinguishable
        # from another valid PSO graph. Require producer receipts separately.
        for alternative in ("POS", "SPO"):
            other = vector(rows, alternative)
            mapped = list(ROW.iter_unpack(other))
            require(mapped != rows, "ineffective role swap")
            alt = self.root / f"{alternative}.seg"
            self.call("build", n, alt, n=n, k=len({t[0] for t in mapped}), size=alt, data=other)
            self.check(alt, mapped)
        # A short source, an overlong source and distinct sorts of disorder.
        for bad in (data[:-1], data + b"!", data + data[:24], data[:24] + data[:-24],
                    encoded(rows[:10] + list(reversed(rows[10:20])) + rows[20:]),
                    encoded(reversed(rows))):
            require(bad != data, "ineffective bad source")
            self.refusal("build", n, "rejected", data=bad)
        for cap in (0, len(source) - 1, (16 << 30) + 1):
            self.refusal("build", n, "rejected", cap, data=data)
        self.refusal("build", n, "rejected", data=data, limits=("--limits", 8, 4096, 512))
        self.refusal("build", n, file, data=data)
        self.refusal("extract", file, P, file)
        require(file.read_bytes() == source, "existing file overwritten")
        self.refusal("read", file, "SOP")
        for selection in ("", f"{P},{P}", f"{P},42", f",{P}", f"{Q},"):
            self.refusal("extract", file, selection, "rejected")
        for limits in ((300_000_001, 512, 128), (128, (3 << 30) + 1, 128),
                       (8, 4096, 512), (1024, 248, 512)):
            self.refusal("check", file, limits=("--limits", *limits))
        self.refusal("read", file, "PSO", limits=("--limits", 1024, 500000, 1))
        corrupt = self.root / "damaged.seg"
        for i in [0, 8, 16, 24, 32, 40, 48, 56, 72, start, start+8, start+16, start+24,
                  start+32, start+48, start+56, len(source)-32, len(source)-24,
                  len(source)-16, len(source)-8]:
            changed = bytearray(source)
            struct.pack_into("<Q", changed, i, MAX)
            corrupt.write_bytes(changed)
            self.refusal("check", corrupt)
        for bad in (source + b"!", source[:-1], source[:start], source[:24]):
            corrupt.write_bytes(bad)
            self.refusal("check", corrupt)
        # A damaged, unselected payload is outside the selective reader's scope.
        corrupt.write_bytes(b"!" + source[1:])
        self.refusal("extract", corrupt, 0, "rejected")
        output = self.root / "selective.tl"
        self.call("extract", corrupt, MAX, output, n=1, k=1, size=output)
        require(FRAME.unpack_from(output.read_bytes()) == (b"TLRECT02", 1, 1, MAX, 1, 1, 3),
                "wrong selective extraction")
        # The only read end is closed before the subprocess inherits stdout.
        for args in [("read", file, "PSO"), ("check", file)]:
            r, w = os.pipe()
            os.close(r)
            with os.fdopen(w, "wb") as closed:
                self.run("segment", *args, reject=True, stdout=closed)


def main(binary):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        test = Test(binary, root)
        seen = []
        for case, rows in enumerate([[], graph()]):
            n = len(rows)
            file = root / f"graph{case}.seg"
            k = len({p for p, _, _ in rows})
            test.call("build", n, file, n=n, k=k, size=file, data=encoded(rows))
            start = test.check(file, rows)
            copy = root / f"same{case}.seg"
            test.call("build", n, copy, file.stat().st_size, n=n, k=k, size=file, data=encoded(rows))
            require(copy.read_bytes() == file.read_bytes(), "exact cap build changed image")
            seen.append({"rows": n, "predicates": k, "bytes": file.stat().st_size})
        pages = test.extract(file, rows)
        test.negative(file, rows, start)
        print(json.dumps(dict(graphs=seen, pages=pages, orders=6,
                              passed=test.ok, refused=test.rejected), sort_keys=True))


if __name__ == "__main__":
    main(*sys.argv[1:])
