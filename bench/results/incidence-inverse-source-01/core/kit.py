"""Controlled offline lane acquisition. Use an immutable verified coarse image."""

from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import hashlib
import importlib
import json
import os
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
budget = importlib.import_module("budget")

FRAME = struct.Struct("<8s5Q8s8s7Q")
FOOT = struct.Struct("<8s3Q")
ENTRY = struct.Struct("<4Q")
HEAD = struct.Struct("<8s7Q32s32x")
JOB = struct.Struct("<5Q")
RESULT = struct.Struct("<14Q")
MODES = ("weave", "adaptive")
COUNTERS = (
    "words",
    "stride",
    "landmarks",
    "pivots",
    "segments",
    "worst",
    "checked",
    "trusted",
    "residual_pages_4096",
    "residual_pages_16384",
    "peak_4096",
    "peak_16384",
    "checks",
    "check_reads",
)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stamp(path):
    st = path.stat()
    assert path.is_file() and not path.is_symlink()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def take(src, pos, size):
    src.seek(pos)
    data = src.read(size)
    assert len(data) == size
    return data


def layout(src, extent, rows, frames):
    magic, count, total, start = FOOT.unpack(take(src, extent - 32, 32))
    assert magic == b"TLCRS001" and (count, total) == (frames, rows)
    assert start + 32 * (count + 1) == extent
    records = take(src, start, count * 32)
    lanes = []
    first = [0]
    end = nt = 0
    previous = -1
    for p, n, at, length in ENTRY.iter_unpack(records):
        assert (
            0 < n <= 300_000_000 and at == end and previous < p and at + length <= start
        )
        assert length % 8 == 0 and length > 192
        tag, one, size, pred, ntot, g, kind, desc, mode, b, r, _, _, _, h = (
            FRAME.unpack(take(src, at, FRAME.size))
        )
        assert (tag, one, size, pred, ntot) == (b"TLRECT02", 1, n, p, n)
        assert (kind, desc) == (b"COARSE01", b"TLBLK001") and 1 <= g <= n
        assert (
            mode in b"FHI"
            and 9 <= b <= 19
            and r in (64, 128, 256, 512, 1024, 2048, 4096)
        )
        B = 1 << b
        q = budget.div(n, B)
        assert q <= 1024 and (q > 1 or b == 9)
        if mode == ord("I"):
            groups = (g - 1) // r
            residual = budget.aligned(n * b)
            aux = budget.aligned(h) + 8 * groups + budget.aligned((b + 1) * q * groups)
            assert length >= 192 + 72 + aux + residual
            pos = at + length - residual
            for j in range(q):
                u = min(B, n - j * B)
                lanes.append((u, b, pos))
                pos += budget.aligned(u * b)
            assert pos == at + length
        first.append(len(lanes))
        previous = p
        nt += n
        end += length
    assert (nt, end) == (rows, start)
    return lanes, first


def directory(first, starts, mode):
    count = len(starts) - 1
    end = starts[-1]
    assert len(first) == budget.FRAMES + 1 and first[-1] == count
    base = budget.directory(budget.FRAMES, count)
    assert starts[0] == base and end <= budget.CAP
    assert all(a <= b and a % 8 == 0 and b % 8 == 0 for a, b in zip(starts, starts[1:]))
    head = HEAD.pack(
        b"TLSKP001",
        1,
        budget.COARSE,
        budget.ROWS,
        budget.FRAMES,
        count,
        end,
        MODES.index(mode),
        bytes.fromhex(budget.IMAGE_PIN),
    )
    data = (
        head
        + struct.pack(f"<{len(first)}Q", *first)
        + struct.pack(f"<{len(starts)}I", *starts)
    )
    assert 0 <= base - len(data) < 8
    return data.ljust(base, b"\0")


@contextmanager
def worker(exe, op, err):
    with (
        err.open("xb") as log,
        subprocess.Popen(
            [str(exe), op], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log
        ) as child,
    ):
        try:
            yield child
            child.stdin.write(bytes(8))
            child.stdin.close()
            assert child.stdout.read(1) == b""
            assert child.wait() == 0
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()


def send(child, lane, data, code=b"", slot=0):
    u, b, off = lane
    assert 0 <= slot < u and len(data) == budget.aligned(u * b)
    assert len(code) % 8 == 0 and len(code) <= budget.limit(u)
    child.stdin.write(JOB.pack(u, b, off, len(code) // 8, slot))
    child.stdin.write(data)
    child.stdin.write(code)
    child.stdin.flush()
    receipt = RESULT.unpack(child.stdout.read(RESULT.size))
    m = dict(zip(COUNTERS, receipt, strict=True))
    assert 1 <= m["stride"] <= 14 and 8 * m["words"] <= budget.limit(u)
    assert m["landmarks"] <= min(u, 65535) and m["pivots"] <= u // 15
    return m


def build(src, lanes, first, exe, mode, out):
    path = out / "shortcut.idx"
    starts = [budget.directory(budget.FRAMES, len(lanes))]
    with worker(exe, mode, out / "build.err") as child, path.open("xb") as dst:
        dst.seek(starts[0])
        for lane in lanes:
            u, b, off = lane
            receipt = send(child, lane, take(src, off, budget.aligned(u * b)))
            size = 8 * receipt["words"]
            words = child.stdout.read(size)
            assert len(words) == size
            dst.write(words)
            starts.append(dst.tell())
            assert starts[-1] <= budget.CAP
        dst.seek(0)
        dst.write(directory(first, starts, mode))
        dst.flush()
        os.fsync(dst.fileno())
    return path


def scan4(n, b, off, page):
    # Sum of distinct pages visited by searching field 0 through the hit.
    # Field ends and page ends are both exclusive.
    width = page * 8
    bias = (off % page) * 8
    pages = budget.div(bias + n * b, width)
    return n + sum(n - (i * width - bias) // b for i in range(1, pages))


def audit(src, path, lanes, first, exe, mode, out):
    totals = Counter()
    strides = Counter()
    lane_count = len(lanes)
    with path.open("rb") as side, worker(exe, "audit", out / "audit.err") as child:
        base = budget.directory(budget.FRAMES, lane_count)
        raw = take(side, 0, base)
        starts = struct.unpack_from(f"<{1 + lane_count}I", raw, 128 + 8 * len(first))
        assert raw == directory(first, starts, mode)
        assert starts[-1] == path.stat().st_size
        for i, lane in enumerate(lanes):
            u, b, off = lane
            size = starts[i + 1] - starts[i]
            assert size <= budget.limit(u)
            code = take(side, starts[i], size)
            st = send(child, lane, take(src, off, budget.aligned(u * b)), code)
            d = st["stride"]
            if mode == "weave" or st["pivots"]:
                assert d == 14
            assert size == 8 * st["words"] and 0 < st["worst"] <= d
            assert 1 <= st["segments"] <= u
            assert 0 <= st["trusted"] <= min(st["checked"], u * (d - 1))
            assert u <= st["checked"] <= u * d
            assert st["checks"] <= st["check_reads"] <= st["checks"] * d
            for name, value in st.items():
                if name in ("peak_4096", "peak_16384", "worst"):
                    totals[name] = max(value, totals[name])
                elif name != "stride":
                    totals[name] += value
            strides[str(d)] += u
            totals["matched_slots"] += u
            totals["switched_lanes"] += int(st["pivots"] > 0)
            totals["scan_fields"] += u * (u + 1) // 2
            for p in [4096, 16384]:
                pages = scan4(u, b, off, p)
                totals[f"scan_pages_{p}"] += pages
                # Conservative bound including the complete selected shortcut lane.
                sidepages = (starts[i] % p + size + p - 1) // p if size else 0
                totals[f"all_lane_pages_{p}"] += sidepages * u
                totals[f"slots_in_residual_page_losing_lanes_{p}"] += u * int(
                    st[f"residual_pages_{p}"] > pages
                )
        assert base + 8 * totals["words"] == path.stat().st_size
        assert totals["matched_slots"] == 937257820
    return dict(totals=totals, slots_by_stride=strides)


def acquire(srcdir, exe, mode, out):
    assert mode in MODES and not out.exists()
    source = srcdir / "image.coarse"
    proof = srcdir / "verified.json"
    assert proof.stat().st_size < 65536
    registration = json.loads(proof.read_bytes())
    assert registration["image_sha256"] == budget.IMAGE_PIN
    assert registration["bytes"] == budget.COARSE
    assert (
        registration["hashes"]["orders.json"]
        == "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df"
    )
    assert (
        registration["hashes"]["streams.tsv"]
        == "bfc41992b575ef401823a4e7c6b7734659752faa58f2cdf8f84a3cce1a121405"
    )
    before = stamp(source)
    exe_id = stamp(exe)
    assert before[2] == budget.COARSE and digest(source) == budget.IMAGE_PIN
    binary = digest(exe)
    out.mkdir()
    with source.open("rb") as src:
        lanes, first = layout(src, budget.COARSE, budget.ROWS, budget.FRAMES)
        assert len(lanes) == 30673 and sum(n for n, _, _ in lanes) == 937257820
        bound = budget.directory(budget.FRAMES, len(lanes)) + sum(
            budget.limit(u) for u, _, _ in lanes
        )
        assert bound <= budget.CAP
        path = build(src, lanes, first, exe, mode, out)
    assert stamp(source) == before and stamp(exe) == exe_id
    index = digest(path)
    identity = stamp(path)
    with source.open("rb") as src:
        lanes, first = layout(src, budget.COARSE, budget.ROWS, budget.FRAMES)
        checked = audit(src, path, lanes, first, exe, mode, out)
    assert index == digest(path) and stamp(path) == identity
    assert stamp(source) == before and stamp(exe) == exe_id and digest(exe) == binary
    receipt = dict(
        **checked,
        sidecar_bytes=identity[2],
        sidecar_upper=bound,
        mode=mode,
        numeric=budget.COARSE + identity[2],
        numeric_cap=4 * budget.ROWS,
        image_sha256=budget.IMAGE_PIN,
        sidecar_sha256=index,
        worker_sha256=binary,
        package_sha256=digest(HERE / "SHA256SUMS"),
    )
    with (out / "verified.json").open("x") as f:
        f.write(json.dumps(receipt, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    os.umask(0o077)
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("usage: kit.py COARSE_RUN EXE weave|adaptive FRESH_RESULT")
    acquire(
        Path(sys.argv[1]), Path(sys.argv[2]).resolve(), sys.argv[3], Path(sys.argv[4])
    )
