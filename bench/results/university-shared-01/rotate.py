"""Apply one controlled 64-label cycle to an authenticated, fresh integer feed."""
from array import array
from compression import zstd
from pathlib import Path
import argparse
import json
import runpy
import struct
import sys

G = runpy.run_path(str(Path(__file__).with_name("generate.py")))
require = G["require"]
digest = G["digest"]
frames = G["frames"]
WIDTH = G["WIDTH"]
MASK = G["MASK"]


def keys(data, count, expected):
    require(digest(data) == expected["file_sha256"], "different stream")
    nblocks = (count + 255) // 256
    out = array("Q")
    for j in range(nblocks):
        base, offset, size = struct.unpack_from("<QII", data, 16 + 16*j)
        raw = zstd.decompress(data[offset:offset+size])
        m = min(count - 256*j, 256)
        require(len(raw) == 8 * m, "bad block")
        values = bytearray(len(raw))
        for k in range(8):
            values[k::8] = raw[m*k:m*(k+1)]
        for delta, in struct.iter_unpack("<Q", values):
            base += delta
            out.append(base)
    require(digest(out) == expected["order_sha256"], "different projection")
    return out


def permute(fwd, rev, m):
    n = len(fwd)
    require(n == len(rev) and 2 <= m <= n, "cycle length")
    idx = [k*n//m for k in range(m)]
    labels = [rev[k] >> WIDTH for k in idx]
    table = dict(zip(labels, labels[1:] + labels[:1]))
    require(len(table) == m, "duplicate label")
    lift = struct.pack("<8sII", b"RING133A", m, 8)
    lift += b"".join(struct.pack("<II", new, old) for old, new in table.items())
    # All these labels are opening positions in the decimal trie. Each
    # occurs only in role 3. The primary label role has closing positions.
    seen = set()
    for k, word in enumerate(fwd):
        label = word & MASK
        if label in table:
            require(label not in seen, "non-unit role")
            seen.add(label)
            fwd[k] = (word & ~MASK) | table[label]
    require(len(seen) == m, "incomplete cycle")
    subjects = [rev[k] & MASK for k in idx]
    for k, target in enumerate(idx):
        rev[target] = (rev[target] & ~MASK) | subjects[k-1]
    return lift


def transform(feed, out):
    proof = json.loads((G["HERE"] / "lineage.json").read_bytes())
    require(sys.byteorder == "little" and digest(feed) == proof["feed_sha256"],
            "requires the committed full feed on a little-endian machine")
    require(zstd.zstd_version_info == (1, 5, 7), "requires zstd 1.5.7")
    change = proof["rotation"]
    at = 16
    for i in range(4):
        p, n, a, b = struct.unpack_from("<IIII", feed, at)
        start = at
        at += 16 + a + b
    current = proof["ordered"][3]
    col = keys(feed[at-b-a:at-b], n, current["pso"])
    rev = keys(feed[at-b:at], n, current["pos"])
    lift = permute(col, rev, change["m"])
    require(digest(lift) == change["lift_sha256"], "rank translation changed")
    first, second = frames(col), frames(rev)
    for raw, data, field in ((col, first, "pso"), (rev, second, "pos")):
        expected = change[field]
        require(digest(data) == expected["file_sha256"] and len(data) == expected["bytes"]
                and digest(raw) == expected["order_sha256"], "changed rotation stream")
    head = struct.pack("<IIII", p, n, len(first), len(second))
    result = feed[:start] + head + first + second + feed[at:]
    require(digest(result) == change["feed_sha256"], "different rotated feed")
    for name, data in (("rotated.bin", result), ("rotated.lift", lift)):
        with (out / name).open("xb") as f:
            f.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    path = parser.parse_args().folder
    transform((path / "pages.bin").read_bytes(), path)
