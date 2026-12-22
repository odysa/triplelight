"""Check the bounded point CLI against independent orderings and byte ceilings."""

import argparse
import hashlib
import itertools
from pathlib import Path
import struct
import subprocess
import tempfile


ORDERS = tuple("".join(p) for p in itertools.permutations("spo"))
HIGH = 2**64 - 1


def ceiling(n, s, p):
    def packed(count, greatest):
        return 8 * ((count * greatest.bit_length() + 63) // 64)

    w, j = (n + 63) // 64, 2 * n // 17
    direct = packed(n, n - 1)
    links = 8 * w + packed(w, j) + packed(j, n - 1)
    groups = 2 * (8 * w + packed(w + 1, n))
    keys = min(17 + 8 * n, 51 + 8 * p + packed(p + 1, n) + packed((n + 511) // 512, 2 * p - 1))
    image = 16 + 30 * 17 + keys + 8 * (s + n) + 2 * direct + links + groups
    arrays = 24 * s + 12 * ((s + 3) // 4) + 32 * w + 8 * j
    vectors = arrays + keys + direct + links + groups + 16640 * p + (16 << 20)
    return vectors, image


def reads(size, dims, order):
    n, s, p = dims
    heap = {"pso": 16 * s, "sop": 24 * p, "osp": 24 * p}.get(order, 0)
    return size + (16 << 20) + max(8 * ((n + 63) // 64), heap)


def run(worker, *args, feed=None, failure=None):
    cmd = [worker, *map(str, args)]
    r = subprocess.run(cmd, input=feed, capture_output=True, timeout=30)
    if failure is not None:
        if r.returncode != 1 or failure not in r.stderr.decode():
            raise ValueError((cmd, r.returncode, r.stderr))
        return {}
    if r.returncode:
        raise ValueError((cmd, r.returncode, r.stderr))
    return {k: int(v) for k, v in (w.split("=") for w in r.stdout.decode().split())}


def expect(receipt, **fields):
    for key, value in fields.items():
        if receipt.get(key) != value:
            raise ValueError((key, value, receipt))


def plan(worker, dims):
    v, disk = ceiling(*dims)
    bill = run(worker, "plan", *dims)
    expect(bill, vector_ceiling=v, image_ceiling=disk)
    for order in (*ORDERS, "open"):
        expect(bill, **{order + "_vectors": reads(disk, dims, order)})
    return v, disk


def data(rows, order, native):
    def key(row):
        return tuple(row["spo".index(field)] for field in order)
    return b"".join(struct.pack("<3Q", *(key(row) if native else row)) for row in sorted(rows, key=key))


def trial(worker, root, name, rows):
    rows = sorted(set(rows))
    dims = (max(1, len(rows)), *(max(1, len({row[i] for row in rows})) for i in [0, 1]))
    v, disk = plan(worker, dims)
    entries = rows + rows[::31]
    spo = root / "subjects"
    spo.write_bytes(data(entries, "spo", True))
    pos = root / "postings"
    image = root / name
    launch = [worker, "native", spo, pos, image, *dims]
    for a, b in ((v - 1, disk), (v, disk - 1)):
        run(*launch, a, b, failure="insufficient build allowance")
        if image.exists():
            raise ValueError("opened output on refusal")
    pos.write_bytes(data(entries, "pos", True))
    bill = run(*launch, v, disk)
    size = image.stat().st_size
    expect(bill, source=len(entries), pos_source=len(entries), rows=len(rows), bytes=size)
    if size > disk:
        raise ValueError("file over ceiling")
    other = image.with_suffix(".pair")
    run(worker, "pair", spo, "-", other, *dims, v, disk, feed=data(rows, "pos", False))
    if other.read_bytes() != image.read_bytes():
        raise ValueError("different images")
    run(*launch, v, disk, failure="AlreadyExists")
    for mode in ("gate", "open"):
        budget = reads(size, dims, mode)
        run(worker, mode, image, *dims, budget - 1, failure="insufficient read allowance")
        run(worker, mode, image, *dims, budget)
    total_reads = []
    for order in ORDERS:
        budget = reads(size, dims, order)
        args = [worker, "native-" + order, image, *dims]
        run(*args, budget - 1, "-", feed=b"", failure="insufficient read allowance")
        feed = data(rows, order, True)
        verdict = run(*args, budget, "-", feed=feed)
        expect(verdict, verified=1, distinct=len(rows))
        run(*args, budget, "-", feed=feed + bytes(24), failure="extra reference")
        other = run(worker, order, image, *dims, budget, "-", feed=data(rows, order, False))
        if other != verdict:
            raise ValueError("reference layout changed costs")
        total_reads.append(verdict["reads"])
    if rows:
        raw = image.read_bytes()
        feed = data(rows, "spo", False)
        read = [worker, "spo", image, *dims, reads(size, dims, "spo"), "-"]
        run(*read, feed=feed[:-1], failure="UnexpectedEof")
        run(*read, feed=feed[24:], failure="reference row")
        image.write_bytes(b"x" + raw[1:])
        run(worker, "gate", image, *dims, reads(size, dims, "open"))
        run(worker, "open", image, *dims, reads(size, dims, "open"), failure="InvalidData")
        image.write_bytes(raw)
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    print(name, len(rows), v, disk, size, *total_reads, digest, sep="\t")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("worker", type=Path)
    worker = cli.parse_args().worker.resolve()
    for dims in ((2**32 - 1,) * 3, (1_253_567_798, 92_498_623, 8604), (100_000_000, 10**8, 8604)):
        plan(worker, dims)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        print("graph", "rows", "vectors", "disk", "actual", *ORDERS, "sha256", sep="\t")
        trial(worker, root, "empty", [])
        trial(worker, root, "singleton", [(HIGH, HIGH, HIGH)])
        trial(worker, root, "sparse", [(i * 137, HIGH - i % 3, i % 187) for i in range(2053)])
        rows = [(i // 19, [0, 47, HIGH][i % 3], i * 97 % 191) for i in range(8192)]
        trial(worker, root, "mixed", rows + [(HIGH, 0, 0), (0, HIGH, HIGH)])
        trial(worker, root, "one-row", [(0, 19 * i, 7) for i in range(1031)])


if __name__ == "__main__":
    main()
