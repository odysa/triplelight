"""Small Python integer oracle and optional executable protocol check."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse
import struct
import subprocess

TABLE = "frame n nnz q11 q21 q12 q22 wedge balanced upper hubs maxprod".replace(" ", "\t")
RUN = "trial mode frames n nnz q11 decode_ns bytes scratch_bytes".replace(" ", "\t")


def need(ok):
    if not ok:
        raise ValueError("fixture disagreement")


def var(n):
    need(0 <= n < 1 << 64)
    parts = [n % 128]
    n //= 128
    while n:
        parts[-1] += 128
        parts.append(n % 128)
        n //= 128
    return bytes(parts)


def sparse(points):
    x = y = 0
    b = bytearray()
    for a, c, m in points:
        new = a != x
        dy = c if new else c-y
        need(a >= x and a > 0 and dy > 0 and m > 0)
        b += var(4*dy + 2*(m > 1) + new)
        if new:
            b += var(a-x)
        if m > 1:
            b += var(m-1)
        x, y = a, c
    return b


def axis(counts):
    body = var(len(counts))
    last = 0
    for key in sorted(counts):
        units, extra = divmod(counts[key], key)
        need(extra == 0 and units > 0)
        body += var(2*(key-last) + (units > 1))
        if units > 1:
            body += var(units-1)
        last = key
    return body


def wire(points):
    head = var(len(points))
    baseline = head + sparse(points)
    if not points:
        return baseline, baseline, "sparse"
    rows, cols = Counter(), Counter()
    cells = {}
    for d, e, h in points:
        rows[d] += h
        cols[e] += h
        cells[d, e] = h
    p, q = min(rows), min(cols)
    inner = [(d-p, e-q, h) for d, e, h in points if d != p and e != q]
    border = axis(rows) + axis(cols)
    thin = head + bytes([0]) + border + var(len(inner)) + sparse(inner)
    full = head + bytes([1]) + border + b"".join(
        var(cells.get((d, e), 0)) for d in sorted(rows)[1:] for e in sorted(cols)[1:])
    winner = min([(baseline, "sparse"), (thin, "pivot_sparse"), (full, "pivot_dense")],
                 key=lambda t: len(t[0]))
    return baseline, *winner


def panel():
    arms = [(i, 1, i) for i in range(2, 25)] + [(1, i, i) for i in range(2, 25)]
    high = 2**32-1
    return [
        [], [(1, 1, 1)], [(1, 1, 2**64-1)], [(high, 1, high)], [(1, high, high)],
        [(1, i, i) for i in range(1, 6)],  # same physical cost, retain sparse
        sorted(arms + [(2, 2, 4)]), sorted(arms + [(1, 1, 7), (2, 2, 4)]),
        [(2, j, 2*j) for j in range(3, 30)],
        [(i, j, i*j) for i in range(1, 9) for j in range(1, 9)],
        [(i, j, i*j) for i in range(2, 25) for j in range(3, 21) if i != j],
        [(i, i, i) for i in (1, 2, 31, 32, 63, 64, 127, 128, 16384, 32_768)],
    ]


def generate():
    frames = panel()
    def header(letter):
        return b"TLJD" + letter + b"001" + struct.pack("<I", len(frames))
    raw, base, adaptive = map(header, [b"M", b"S", b"A"])
    rows, names = [TABLE], []
    totals = [len(frames), 0, 0, 0]
    for index, cells in enumerate(frames):
        n = sum(h for _, _, h in cells)
        raw += struct.pack("<IIQ", index, len(cells), n)
        raw += b"".join(struct.pack("<IIQ", *c) for c in cells)
        first, choice, name = wire(cells)
        base += first
        adaptive += choice
        names.append(name)
        moments = [sum(h * d**i * e**j for d, e, h in cells)
                   for i, j in [(1, 1), (2, 1), (1, 2), (2, 2)]]
        extra = [sum(h * (d-1) * (e-1) for d, e, h in cells),
                 sum(h for d, e, h in cells if d == e), sum(h for d, e, h in cells if d < e),
                 sum(h for d, e, h in cells if min(d, e) >= 16),
                 max((d*e for d, e, h in cells), default=0)]
        totals[1] += n
        totals[2] += len(cells)
        totals[3] += moments[0]
        rows.append("\t".join(map(str, [index, n, len(cells)] + moments + extra)))
    need(set(names) == {"sparse", "pivot_sparse", "pivot_dense"})
    need(names[5] == "sparse" and names[6] == "pivot_sparse" and names[9] == "pivot_dense")
    return raw, {"adaptive.bin": adaptive, "sparse.bin": base,
                 "direct.tsv": ("\n".join(rows) + "\n").encode()}, names, totals


def exercise(exe, root, raw, expected, names, totals):
    exe = exe.resolve(strict=True)
    root.mkdir(mode=0o700)
    def call(label, *args, reject=False, capture=False):
        p = subprocess.run([exe, *args], capture_output=True, timeout=10, cwd=root)
        for suffix, body in [("stdout", p.stdout), ("stderr", p.stderr),
                             ("exit", str(p.returncode).encode()+b"\n")]:
            (root/(label+"."+suffix)).write_bytes(body)
        need(p.returncode == int(reject) and bool(p.stderr) == reject and bool(p.stdout) == capture)
        return p.stdout.decode().splitlines()
    (root/"raw").write_bytes(raw)
    call("build", "build", "raw", "build")
    for name, content in expected.items():
        need((root/"build"/name).read_bytes() == content)
    frames = (root/"build/frames.tsv").read_text().splitlines()
    need([r.split("\t")[-1] for r in frames[1:]] == names)
    call("again", "build", "raw", "build", reject=True)
    call("direct", "direct", "raw", "direct.tsv")
    need((root/"direct.tsv").read_bytes() == expected["direct.tsv"])
    for name in ("sparse", "adaptive"):
        wire_path = f"build/{name}.bin"
        call(name+"-compare", "compare", "raw", wire_path)
        call(name+"-check", "check", wire_path, name+".tsv")
        need((root/(name+".tsv")).read_bytes() == expected["direct.tsv"])
        for mode in ("q11", "batch"):
            lines = call(name+"-"+mode, "run", wire_path, mode, "2", capture=True)
            need(len(lines) == 4 and lines[0] == RUN)
            sizes = set()
            for i, line in enumerate(lines[1:]):
                fields = line.split("\t")
                need(fields[:6] == [str(i), mode] + list(map(str, totals)))
                need(len(fields) == 9 and int(fields[6]) >= 0)
                need(int(fields[7]) == len(expected[name+".bin"]))
                sizes.add(int(fields[8]))
            need(len(sizes) == 1 and ((sizes == {0}) == (name == "sparse")))
    (root/"cut").write_bytes(expected["adaptive.bin"][:-1])
    (root/"extra").write_bytes(raw+b"!")
    call("cut", "check", "cut", "invalid.tsv", reject=True)
    call("extra", "compare", "extra", "build/adaptive.bin", reject=True)
    call("raw-extra", "direct", "extra", "invalid-raw.tsv", reject=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument("--binary", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    need(bool(args.binary) == bool(args.out))
    raw, expected, names, totals = generate()
    for name, content in {"joint.bin": raw, **expected}.items():
        print(sha256(content).hexdigest(), len(content), name)
    print(*totals)
    print(*names)
    if args.binary:
        exercise(args.binary, args.out, raw, expected, names, totals)
