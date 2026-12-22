"""Count subject and object groups per predicate on the two fixed SPO populations."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
from struct import Struct
import sys


TRIPLE = Struct("<3Q")
HEADER = Struct("<8sQQ")
WORD = Struct("<Q")
SUBJECTS = 92_498_623
PREDICATES = 8604
POS_LABELS = 369_686_747
IMAGE = "a360a1a073f471d677c41b5352bb98d00912df1f059484e627740f85b1c9ee89"
FEEDS = {
    "sample": (
        100_000_000,
        "722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c",
    ),
    "spo": (
        1_253_567_798,
        "1c7d997a146538cb5c0db3bdada9139e3e95af1bae7e032ac2815c70dfdc8805",
    ),
    "pos": (
        1_253_567_798,
        "53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e",
    ),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def census(src, pos, chunk=65536):
    """The producer verifies key order and uniqueness. Runs may straddle every buffer."""
    stream = sha256()
    table = {}
    total = heads = length = 0
    old_a = old_b = None

    def close(p, size):
        cell = table.get(p)
        if cell is None:
            table[p] = [size, 1, int(size == 1), size, size * (size - 1) // 2]
        else:
            cell[0] += size
            cell[1] += 1
            cell[2] += size == 1
            if size > cell[3]:
                cell[3] = size
            cell[4] += size * (size - 1) // 2

    require(chunk > 0, "chunk")
    while data := src.read(chunk * TRIPLE.size):
        require(len(data) % TRIPLE.size == 0, "partial key")
        stream.update(data)
        total += len(data) // TRIPLE.size
        for a, b, _ in TRIPLE.iter_unpack(data):
            if a == old_a and b == old_b:
                length += 1
                continue
            if length:
                close(old_a if pos else old_b, length)
            heads += a != old_a
            old_a, old_b, length = a, b, 1
    if length:
        close(old_a if pos else old_b, length)
    require(sum(row[0] for row in table.values()) == total, "run accounting")
    keys = sorted(table)
    return dict(
        rows=total,
        heads=heads,
        groups=sum(row[1] for row in table.values()),
        sha256=stream.hexdigest(),
        predicates=len(keys),
        key_digest=sha256(b"".join(WORD.pack(k) for k in keys)).hexdigest(),
        columns=[table[k][:2] for k in keys],
        fanouts=[table[k][2:] for k in keys],
    )


def alphabet_size(src, reduced=False):
    """Skip one original TLSUCC03 alphabet without unpacking its sorted values."""

    def word():
        return WORD.unpack(src.read(8))[0]

    def blocks(bits):
        return (bits + 63) // 64

    # Bits::directory includes one packed rank sample per 512 high bits.
    def directory(bits):
        return blocks(bits) + (bits + 511) // 512

    mode, count = word(), word()
    if mode == 6:
        cuts = word()
        require(not reduced and 1 <= cuts <= 256 and cuts < count, "collapsed alphabet")
        src.seek(16 * cuts, 1)
        require(alphabet_size(src, True) == count, "inner count")
        return count
    if mode < 3:
        skip = count if mode == 0 else mode
    elif mode in (3, 4):
        lanes = word()
        skip = 1 + (directory(lanes) if mode == 3 else lanes)
    else:
        require(mode == 5, "unknown alphabet")
        shift, high = word(), word()
        skip = 1 + directory(high) + blocks(count * shift)
    src.seek(8 * skip, 1)
    return count


def header(path):
    with path.open("rb") as src:
        checksum = file_digest(src, "sha256").hexdigest()
        require(checksum == IMAGE, "historical D image")
    with path.open("rb") as src:
        magic, n, m = HEADER.unpack(src.read(HEADER.size))
        require(magic == b"TLSUCC03" and n == FEEDS["sample"][0], "header")
        sizes = [alphabet_size(src) for _ in range(3)]
    return dict(sha256=checksum, alphabet=sizes, rows=n, groups=m)


def verify(arm, data):
    actual = data["columns"]
    require((data["rows"], data["sha256"]) == FEEDS[arm], "wrong source")
    require(
        len(actual) == data["predicates"]
        and all(type(x) is int and type(y) is int and 0 < y <= x for x, y in actual),
        "counts",
    )
    require(
        sum(x for x, y in actual) == data["rows"]
        and sum(y for x, y in actual) == data["groups"],
        "sums",
    )
    require(len(data["fanouts"]) == len(actual), "fanout count")
    for (n, k), (ones, peak, pairs) in zip(actual, data["fanouts"], strict=True):
        require(
            all(type(v) is int for v in (ones, peak, pairs))
            and 0 <= ones <= k
            and 1 <= peak <= n,
            "fanout bounds",
        )
        if ones == k:
            require(n == k and peak == 1 and pairs == 0, "all singletons")
        else:
            require(
                2 <= peak <= n - ones - 2 * (k - ones - 1)
                and n - ones <= peak * (k - ones),
                "maximum degree",
            )
            require(
                max(n - k, peak * (peak - 1) // 2) <= pairs
                and 2 * pairs <= (peak - 1) * (n - ones),
                "wedge count",
            )
    if arm == "pos":
        require(
            data["heads"] == data["predicates"] == PREDICATES
            and data["groups"] == POS_LABELS,
            "POS census",
        )
    elif arm == "spo":
        require(
            data["heads"] == SUBJECTS and data["predicates"] == PREDICATES, "SPO census"
        )
    else:
        image = data["image"]
        require(
            image["sha256"] == IMAGE
            and image["rows"] == data["rows"]
            and len(image["alphabet"]) == 3
            and 0 < image["alphabet"][2] <= data["rows"],
            "sample header",
        )
        require(
            data["groups"] == image["groups"]
            and image["alphabet"][:2] == [data["heads"], data["predicates"]],
            "D image and sample disagree",
        )


def reconcile(root):
    samples = {}
    for k in FEEDS:
        item = json.loads((root / (k + ".json")).read_bytes())
        verify(k, item)
        if k != "sample":
            receipt = json.loads((root / (k + ".reader")).read_bytes())
            require(
                receipt
                == dict(
                    schema="native-feed-v1",
                    order=k,
                    encoding="u64le[3]",
                    rows=item["rows"],
                    sha256=item["sha256"],
                    sample=0,
                    sample_sha256=None,
                ),
                "native producer",
            )
        samples[k] = item
    a, b = samples["spo"], samples["pos"]
    require(
        a["key_digest"] == b["key_digest"]
        and [x for x, y in a["columns"]] == [x for x, y in b["columns"]],
        "predicate populations",
    )
    for ((n, s), (_, o)), ((_, smax, _), (_, omax, _)) in zip(
        zip(a["columns"], b["columns"]), zip(a["fanouts"], b["fanouts"]), strict=True
    ):
        require(smax <= o and omax <= s and n <= s * o, "simple bipartite relation")
    return {
        k: {
            **{
                key: val
                for key, val in item.items()
                if key not in ("columns", "fanouts")
            },
            "singletons": sum(x[0] for x in item["fanouts"]),
            "peak": max(x[1] for x in item["fanouts"]),
            "wedges": sum(x[2] for x in item["fanouts"]),
        }
        for k, item in samples.items()
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("arm", choices=(*FEEDS, "reconcile"))
    cli.add_argument("--image", type=Path)
    cli.add_argument("--root", type=Path, default=Path("."))
    args = cli.parse_args()
    if args.arm == "reconcile":
        result = reconcile(args.root)
    else:
        result = census(sys.stdin.buffer, args.arm == "pos")
        if args.arm == "sample":
            result["image"] = header(args.image)
        print(json.dumps(result, sort_keys=True, separators=(",", ":")), flush=True)
        verify(args.arm, result)
        return
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
