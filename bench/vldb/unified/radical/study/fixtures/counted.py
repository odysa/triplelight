"""Check both counted migration commands on a small ordered multiset."""

import argparse
import struct
import subprocess
import tempfile
from pathlib import Path

from native_budget import GIB, decide, paired

MAX = (1 << 64) - 1


def run(*args, source=None, reject=False):
    p = subprocess.run(
        args,
        input=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=12,
    )
    if reject:
        if p.returncode != 1 or b"panicked" in p.stderr:
            raise ValueError((args, p.returncode, p.stderr))
    else:
        p.check_returncode()
    return p.stdout


def encode(rows):
    return b"".join(struct.pack("<QQQ", *row) for row in rows)


def verify(scan, census, prior, root):
    rows = sorted(
        (s, MAX if k % 3 else 0, MAX if k == 0 else k)
        for s in [0, 1, 2, 7, MAX]
        for k in range(257)
        if k % 3 == 0 or s in (0, 1, 7)
    )
    spo = encode(rows)
    pos = sorted(rows + rows[:33], key=lambda a: a[1:] + a[:1])
    for cap in ("4", "65536"):
        left = root / "left"
        left.write_bytes(run(census, "spo", "-", cap, source=spo))
        expected = None
        for mode in ("native", "pair"):
            payload = (
                encode((p, o, s) for s, p, o in pos)
                if mode == "native"
                else encode(pos)
            )
            order = "pos" if mode == "native" else "pos-spo"
            right, data = root / "right", root / "pos"
            data.write_bytes(payload)
            right.write_bytes(run(census, order, "-", source=payload))
            counts = paired(left, right)
            labels = counts["labels"]
            if labels != 257 or counts["rows"] != len(rows):
                raise ValueError("census disagreement")
            inventory = decide(counts, GIB, 0, GIB, GIB)
            if not inventory["preallocated_fits"]:
                raise ValueError("unexpected decision")
            for i, (binary, cmd, options) in enumerate(
                [(scan, mode, []), (scan, mode + "-counted", [str(labels)])]
                + ([(prior, mode, [])] if prior else [])
            ):
                image = root / f"{cap}-{mode}-{i}"
                record = run(
                    binary, cmd, "file", "-", cap, data, image, *options, source=spo
                )
                if (b"expected_labels=257" in record) != bool(options):
                    raise ValueError("incorrect dispatch")
                if expected is None:
                    expected = image.read_bytes()
                if (
                    image.read_bytes() != expected
                    or len(expected) > inventory["inventory"]["wire_ceiling"]
                ):
                    raise ValueError("incorrect image")
                proof = run(scan, "walk-smaller-spo", "-", image, str(GIB), source=spo)
                if b"verified=1" not in proof:
                    raise ValueError("missing verification")
            bad = root / "forbidden"
            for options in ([], ["256"], ["258"], ["0"], ["-1"], ["257", "257"]):
                run(
                    scan,
                    mode + "-counted",
                    "file",
                    "-",
                    cap,
                    data,
                    bad,
                    *options,
                    source=spo,
                    reject=True,
                )
                if bad.exists():
                    raise ValueError("rejected count created output")
            run(scan, mode, "file", "-", cap, data, bad, "257", source=spo, reject=True)
            if bad.exists():
                raise ValueError("legacy command accepted a count")
        print(f"rows={len(rows)} cap={cap} labels={labels} bytes={len(expected)}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scan", type=Path)
    p.add_argument("census", type=Path)
    p.add_argument("--prior", type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        verify(args.scan, args.census, args.prior, Path(temp))


if __name__ == "__main__":
    main()
