"""Small independent CLI tests. No TLRECT images or engine outputs."""

from itertools import permutations
from pathlib import Path
from struct import Struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROW = Struct("<QQQ")
MAX = (1 << 64) - 1
PROGRAM = Path(sys.argv[1]).resolve(strict=True)
CASES = 0


def wire(rows):
    return b"".join(ROW.pack(*row) for row in rows)


def point(row):
    return ",".join(map(str, row))


def run(status, *args, data=b""):
    global CASES
    result = subprocess.run([PROGRAM, *args], input=data, capture_output=True, timeout=8)
    if result.returncode != status:
        raise AssertionError((args, result.returncode, result.stdout, result.stderr))
    CASES += 1
    return result.stdout.decode(), result.stderr.decode()


def expect(ok):
    if not ok:
        raise AssertionError("unexpected comparator result")


def tiny(root):
    src = root / "facts.raw"
    a = root / "first.bin"
    b = root / "second.bin"
    rows = sorted([
        (0, 2, MAX), (MAX, 0, 1), (1, 1, 1), (1, 1, 256), (1, 257, 0),
        (1, 0, 257), (255, 256, 65536), (256, 255, 255), (0, 3, 2),
        (1, 0, 0), (1, 1, 0), (0, MAX, 0), (0, 2, 1),
    ])
    source = wire(rows)
    src.write_bytes(source)
    tagged = [dict(zip("SPO", row, strict=True)) for row in rows]
    for order in map("".join, permutations("SPO")):
        physical = sorted(tuple(record[key] for key in order) for record in tagged)
        expected = wire(physical)
        a.write_bytes(expected)
        b.write_bytes(expected)
        stdout, stderr = run(0, src, order, a, b, "-", data=expected)
        summary = (f"reference\torder={order}\trows={len(rows)}\tbytes={len(source)}"
                   f"\tfirst={point(physical[0])}\tlast={point(physical[-1])}")
        lines = stdout.splitlines()
        expect(lines[0] == summary and not stderr)
        expect(len(lines) == 4 and all(line.startswith("ok\t") for line in lines[1:]))
        first = bytearray(expected)
        first[0] ^= 1
        middle = bytearray(expected)
        middle[24 * 6 + 9] ^= 1
        final = bytearray(expected)
        final[-1] ^= 1
        for bad, reason in [
            (b"", "short"), (expected[:-1], "short"), (expected[0:-24], "short"),
            (expected + b"\0", "extra"), (expected + expected[-24:], "extra"),
            (first, "mismatch row=0 "), (middle, "mismatch row=6 "),
            (final, f"mismatch row={len(rows)-1} "),
            (expected[:24] + expected[:-24], "mismatch row=1 "),
            (expected[24:48] + expected[:24] + expected[48:], "mismatch row=0 "),
        ]:
            a.write_bytes(bad)
            stdout, _ = run(1, src, order, a, b)
            lines = stdout.splitlines()
            expect(reason in lines[1] and lines[1].startswith("failed\tindex=0"))
            expect(lines[2].startswith("ok\tindex=1"))
        stdout, _ = run(1, src, order, b, "-", data=expected[:-2])
        expect("ok\tindex=0" in stdout and "failed\tindex=1" in stdout and "partial=22" in stdout)
        # Same count, same endpoints, unique and ordered, but one substituted ID.
        for i in range(1, len(physical)-1):
            x, y, z = physical[i]
            if z < MAX and (x, y, z + 1) < physical[i+1]:
                forged = physical.copy()
                forged[i] = x, y, z + 1
                break
        else:
            raise AssertionError("fixture needs a gap")
        stdout, _ = run(1, src, order, "-", b, data=wire(forged))
        expect(f"mismatch row={i} " in stdout and "ok\tindex=1" in stdout)
        stdout, _ = run(1, src, order, "-", root / "absent", b, data=expected + b"x")
        expect(stdout.count("failed\t") == 2 and "ok\tindex=2" in stdout)
        if order != "SPO":
            run(1, src, order, "-", data=source)
    for bad in (source[:-1], source[1:], source[:24] + source[:-24],
                source[24:48] + source[:24] + source[48:]):
        src.write_bytes(bad)
        run(2, src, "OSP", b)
    src.write_bytes(b"")
    stdout, _ = run(0, src, "SPO", "-")
    expect("rows=0\tbytes=0\tfirst=-\tlast=-" in stdout)
    run(1, src, "SPO", "-", data=b"x")
    run(1, src, "SPO", root / "missing", "-")
    run(2, src, "SPO")
    run(2, src, "POS", "-", "-")
    for invalid in ("spo", "OP", "SSP", "SPOT", "π"):
        run(2, src, invalid, "-")


def across_blocks(root):
    n = 16384
    src = root / "boundary.raw"
    rows = wire((s, 7, n - s) for s in range(n + 1))
    src.write_bytes(rows)
    osp = wire((o, n - o, 7) for o in range(n + 1))
    run(0, src, "SPO", "-", data=rows)
    run(0, src, "OSP", "-", data=osp)
    stdout, _ = run(1, src, "OSP", "-", data=osp[:-24])
    expect(f"bytes={n*24} partial=0" in stdout)
    stdout, _ = run(1, src, "SPO", "-", data=rows[:-24] + rows[-48:-24])
    expect(f"mismatch row={n} " in stdout)
    src.write_bytes(rows[:-24] + rows[-48:-24])
    _, err = run(2, src, "SOP", "-")
    expect(f"strictly increasing SPO at row {n}" in err)


with TemporaryDirectory() as temp:
    tiny(Path(temp))
    across_blocks(Path(temp))

print(f"passed\tcommands={CASES}\torders=6\tboundary=16384")
