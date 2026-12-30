"""Cold correctness replay of one inverse lookup on an already admitted immutable pair."""

from pathlib import Path
import importlib
import json
import os
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
kit = importlib.import_module("kit")
budget = kit.budget


def check(root, exe, result, i, j, x, log):
    source = root / "image.coarse"
    index = result / "shortcut.idx"
    stamps = [kit.stamp(p) for p in (source, index, exe)]
    receipt = json.loads((result / "verified.json").read_bytes())
    assert receipt["package_sha256"] == kit.digest(kit.HERE / "SHA256SUMS")
    assert receipt["image_sha256"] == kit.digest(source) == budget.IMAGE_PIN
    assert receipt["worker_sha256"] == kit.digest(exe)
    assert receipt["sidecar_sha256"] == kit.digest(index)
    assert receipt["sidecar_bytes"] == stamps[1][2] <= budget.CAP
    with source.open("rb") as src, index.open("rb") as side:
        lanes, first = kit.layout(src, budget.COARSE, budget.ROWS, budget.FRAMES)
        assert 0 <= i < budget.FRAMES and 0 <= j < first[i + 1] - first[i]
        at = first[i] + j
        lane = lanes[at]
        n, b, off = lane
        assert 0 <= x < n
        starts = struct.unpack(
            f"<{len(lanes) + 1}I",
            kit.take(side, 128 + 8 * len(first), 4 * (1 + len(lanes))),
        )
        expected = kit.directory(first, starts, receipt["mode"])
        assert kit.take(side, 0, len(expected)) == expected
        size = starts[at + 1] - starts[at]
        assert size <= budget.limit(n)
        code = kit.take(side, starts[at], size)
        raw = kit.take(src, off, budget.aligned(n * b))
        with kit.worker(exe, "point", log) as child:
            got = kit.send(child, lane, raw, code, x)
        rank = got["segments"]
        assert 0 <= rank < n
        byte, bit = divmod(rank * b, 8)
        assert (int.from_bytes(raw[byte : byte + 4], "little") >> bit) % (1 << b) == x
        assert 1 <= got["worst"] <= got["stride"] <= 14
    assert [kit.stamp(p) for p in (source, index, exe)] == stamps
    return dict(
        frame=i, lane=j, slot=x, posting_position=rank, checked_fields=got["worst"]
    )


if __name__ == "__main__":
    os.umask(0o077)
    if not __debug__ or len(sys.argv) != 8:
        raise SystemExit(
            "usage: point.py COARSE_RUN EXE RESULT FRAME LANE SLOT FRESH_ERR_FILE"
        )
    _, root, exe, out, i, j, x, log = sys.argv
    print(
        json.dumps(
            check(
                Path(root),
                Path(exe).resolve(),
                Path(out),
                int(i),
                int(j),
                int(x),
                Path(log),
            ),
            sort_keys=True,
        )
    )
