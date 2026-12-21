"""Synthetic generated two-order ingestion with strict all-order reconstruction."""

import json
import struct
import subprocess
import random
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
import sys
import order_policy as plan

if not __debug__:
    raise RuntimeError("enable assertions for this verification")

root = Path(sys.argv[1]).resolve()
os.environ.update(plan.READER)
orders = ("spo", "sop", "pso", "pos", "osp", "ops")


def check(values, path, label):
    rows = sorted(set(values))
    n = len(rows)
    s = max(1, len({r[0] for r in rows}))

    def wire(order, doubles=False):
        cols = tuple("spo".index(x) for x in order)
        records = [tuple(r[i] for i in cols) for r in rows]
        return b"".join(
            struct.pack("<QQQ", *row) * (2 if doubles else 1) for row in sorted(records)
        )

    u = path / "db"
    spo = wire("spo")
    pos = wire("pos", True)
    (path / "rows").write_bytes(spo)
    read, write = os.pipe()

    def deliver():
        with os.fdopen(write, "wb") as f:
            f.write(spo)

    with ThreadPoolExecutor(max_workers=1) as pool:
        f = pool.submit(deliver)
        out = subprocess.run(
            [
                root / "checked-stream",
                "build",
                str(n),
                str(s),
                "384",
                "-",
                f"/dev/fd/{read}",
                u,
            ],
            pass_fds=(read,),
            input=pos,
            stdout=subprocess.PIPE,
            timeout=60,
            check=True,
        )
        os.close(read)
        f.result()
    got = json.loads(out.stdout)
    assert got["total"] == u.stat().st_size and (
        got["distinct"],
        got["pos_records"],
        got["spo_records"],
    ) == (n, 2 * n, n)
    pilot = root
    settings = {**os.environ, **plan.MATERIALIZED}
    filename = path / "pilot"
    build = subprocess.run(
        [pilot / "relation-trial", "D", "build", path / "rows", filename],
        env=settings,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert not build.returncode, (build.returncode, build.stderr)
    assert (
        json.loads(build.stdout)["input_rows"] == n
        and filename.read_bytes() == u.read_bytes()
    ), (build.stdout, got)
    (path / "pos").write_bytes(wire("pos"))
    comp = subprocess.run(
        [
            pilot / "stream",
            "compare",
            str(n),
            str(s),
            "384",
            path / "pos",
            path / "rows",
            filename,
        ],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert not comp.returncode, (comp.returncode, comp.stderr)
    assert json.loads(comp.stdout)["total"] == got["total"]
    verify = subprocess.run(
        [root / "checked-stream", "verify", u, "384"],
        check=True,
        capture_output=True,
        timeout=60,
    )
    assert json.loads(verify.stdout)["distinct"] == n
    for k, order in enumerate(orders):
        expected = wire(order)
        cmd = [root / "succinct-replay", order, u, str(n), str(384 << 20)]
        reference = subprocess.run(
            [root / "order-feed", order, path / "rows", str(n), "-"],
            capture_output=True,
            timeout=60,
            check=True,
        )
        assert (
            reference.stdout == expected and json.loads(reference.stderr)["rows"] == n
        )
        ok = subprocess.run(cmd, input=expected, capture_output=True, timeout=60)
        assert ok.returncode == 0, (label, k, ok.stderr)
        assert ok.stdout.startswith(f"verified=1 order={k} rows={n} ".encode())
        for bad in (expected[:-1], expected + b"!", expected[1:] + b"x"):
            err = subprocess.run(cmd, input=bad, capture_output=True, timeout=60)
            assert err.returncode != 0 and b"verified=1" not in err.stdout
    print(label, json.dumps(got, sort_keys=True), flush=True)


rng = random.Random(771)
data = (
    [(0, 0, 0), (2**64 - 1, 0, 1), (2**64 - 1, 2**64 - 1, 2**64 - 1), (5, 1, 0)],
    [
        (rng.randrange(1024), rng.randrange(13), rng.randrange(61) * 23497)
        for _ in range(16000)
    ],
    [
        (s, p, o)
        for s in range(240)
        for p in range(3)
        for o in range(16)
        if (s % 4 + p + o) % 5
    ],
)
for i, rows in enumerate(data):
    with tempfile.TemporaryDirectory() as path:
        check(rows, Path(path), i)
print(
    "equal images and 3 stream comparisons, passed 18 independent sorts, 18 full scans and 54 intentional rejections"
)
