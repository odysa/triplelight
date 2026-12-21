"""Audit complete file-identical builds and model logical-order POS reads."""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from itertools import accumulate
from struct import Struct

from check_comparison import layout, require
from plan import ITEMS, STORES, TRIPLES
from verify_frames import BLOCK, DIRECTORY, HEADER, Index, REFERENCE, ROW

RANK = Struct("<Q")
LIMIT = 256 << 10
PAGE = 4096
SPARSE = tuple((ITEMS - 1) // stride + 1 for stride in (53, 47))


def capture(work, inventory):
    """Read already-built replicas. Check SHA-256 before and after the audit."""
    stores = {arm: work / str(i) / "db" for i, arm in enumerate(STORES)}

    def matching():
        for arm, root in stores.items():
            require(layout.store_files(root, 4) == inventory[arm], "different replica")

    matching()
    frames = {k: [] for k in STORES}
    degrees = []
    digests = {}
    for order in layout.FILES[2:]:
        with ExitStack() as stack:
            readers = {k: Index(root / order, stack) for k, root in stores.items()}
            digest = sha256()
            previous = None
            for rank in range(readers["main"].blocks):
                expected = readers["main"].read(rank)
                digest.update(RANK.pack(rank))
                for row in expected:
                    digest.update(ROW.pack(*row))
                    if order == "pos":
                        if previous != row[:2]:
                            previous = row[:2]
                            degrees.append(0)
                        degrees[-1] += 1
                for arm, idx in readers.items():
                    require(idx.count == TRIPLES, "wrong index size")
                    if arm != "main":
                        require(idx.read(rank) == expected, "decoded rows differ")
                    if order == "pos":
                        size = idx.entry(rank)[4] & 0xffffffff
                        offset = idx.offsets[rank]
                        frame = [offset, size]
                        if size == REFERENCE.size:
                            at, _, _, left, _, right, _ = REFERENCE.unpack_from(idx.data, offset)
                            frame.extend((at, left, right))
                        frames[arm].append(frame)
            digests[order] = digest.hexdigest()
    matching()
    return dict(logical_sha256=digests, frames=frames, prefix_degrees=degrees)


def physical(record, inventory):
    """Reject skipped ranks, neutralized donor charges and malformed offsets."""
    blocks = (TRIPLES + BLOCK - 1) // BLOCK
    degrees = record["prefix_degrees"]
    require(sum(degrees) == TRIPLES and min(degrees) > 0 and
            all(degrees.count(k) == 1 for k in SPARSE), "degree population changed")
    require(set(record["frames"]) == set(STORES), "different store roster")
    for name, frames in record["frames"].items():
        require(len(frames) == blocks, "wrong number of POS ranks")
        offset = HEADER.size
        for frame in sorted(frames):
            require(frame[0] == offset and len(frame) in (2, 5), "invalid POS extent")
            offset += frame[1]
            if len(frame) == 2:
                require(27 <= frame[1] <= 6171, "invalid inline length")
            else:
                _, size, at, left, right = frame
                require(name in ("shared", "combined") and size == REFERENCE.size and
                        at >= HEADER.size and 27 <= left <= 6171 and
                        (right == 0 or 27 <= right <= 6171) and at + left + right <=
                        inventory[name]["osp"]["bytes"] - 32 - blocks * DIRECTORY.size,
                        "bad OSP donor extent")
        require(offset + 32 + blocks * DIRECTORY.size == inventory[name]["pos"]["bytes"],
                "incorrect POS coverage")
        if name in ("main", "control", "adaptive"):
            require(frames == sorted(frames), "ordinary index is out of order")
    require(record["frames"]["main"] == record["frames"]["control"], "V5 control drift")
    for projected, local in (("shared", "control"), ("combined", "adaptive")):
        for a, b in zip(record["frames"][projected], record["frames"][local], strict=True):
            require(len(a) == 5 or a[1] == b[1], "inline length changed")


def ordered(frames):
    """Rearrange the same encoded payloads, preserving reference choices."""
    offset = HEADER.size
    for _, size, *other in frames:
        yield [offset, size, *other]
        offset += size


def reads(frames, start, end):
    """Exact 256 KiB POS coalescer, plus ungrouped complete OSP demands.

    Each query is separate. Count unique 4 KiB pages touched within each
    file and each request. Exclude directories, prefix lookup and retries.
    """
    total = Counter()
    pages = set()
    donors = set()
    expected = None
    accumulated = 0
    for offset, size, *other in frames[start // BLOCK:(end + BLOCK - 1) // BLOCK]:
        if offset != expected or accumulated + size > LIMIT:
            total["pos_calls"] += 1
            accumulated = 0
        expected = offset + size
        accumulated += size
        total.update(pos_bytes=size, frames=1)
        pages.update(range(offset // PAGE, (expected - 1) // PAGE + 1))
        if other:
            at, left, right = other
            total.update(donor_calls=1, donor_bytes=left + right)
            donors.update(range(at // PAGE, (at + left + right - 1) // PAGE + 1))
    total.update(pos_pages=len(pages), donor_pages=len(donors))
    return total


def analyze(record, inventory):
    physical(record, inventory)
    summary = {}
    for name, observed in record["frames"].items():
        for suffix, frames in (("observed", observed), ("ordered", list(ordered(observed)))):
            values = {k: Counter() for k in ("sparse", "long", "all")}
            rows = record["prefix_degrees"]
            for n, end in zip(rows, accumulate(rows), strict=True):
                cost = reads(frames, end - n, end)
                cost["queries"] = 1
                if n in SPARSE:
                    values["sparse"].update(cost)
                if n >= 512:
                    values["long"].update(cost)
                values["all"].update(cost)
            summary[f"{name}/{suffix}"] = values
    return summary
