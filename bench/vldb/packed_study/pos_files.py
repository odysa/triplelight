"""Byte and rank audit. A receipt exposes only costs, positions and digests."""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256

from check_comparison import layout, require
from pos_oracle import Frame, validate
from pos_plan import ARMS
from verify_frames import BLOCK, DIRECTORY, HEADER, Index, REFERENCE, ROW


def payload(index, rank):
    size = index.entry(rank)[4] & 0xffffffff
    at = index.offsets[rank]
    return index.data[at:at+size]


def audit(stores, files, count):
    """Check the complete permutation and exact payload choices per physical store."""
    def unchanged():
        for arm in ARMS:
            require(layout.store_files(stores[arm], 4) == files[arm], "store bytes changed")

    unchanged()
    logical = sha256()
    frames = []
    previous = None
    predicates = 0
    controls = {arm: dict(selected=[], logical=sha256()) for arm in ARMS}
    prefix_degrees = []
    with ExitStack() as stack:
        index = {arm: Index(stores[arm] / "pos", stack) for arm in ARMS}
        require(all(i.count == count for i in index.values()), "different POS cardinalities")
        local, shared = index["independent"], index["immediate"]
        for i in range(local.blocks):
            rows = local.read(i)
            matching = rows[0][:2] == previous
            own_keys = 0
            for row in rows:
                logical.update(ROW.pack(*row))
                if row[:2] != previous:
                    if not previous or previous[0] != row[0]:
                        predicates += 1
                    previous = row[:2]
                    prefix_degrees.append(0)
                    own_keys += 1
                prefix_degrees[-1] += 1
            plain, ref = payload(local, i), payload(shared, i)
            donor = 0
            if len(ref) == REFERENCE.size:
                _, _, _, a, _, b, _ = REFERENCE.unpack(ref)
                donor = a + b
            else:
                require(plain == ref, "scatter changed a local payload")
            frames.append(Frame(own_keys + int(matching), matching, len(plain), donor, shared.slots[i]))
            for arm, reader in index.items():
                require(arm == "independent" or reader.read(i) == rows, "ordered row mismatch")
                encoded = payload(reader, i)
                if len(encoded) == REFERENCE.size:
                    require(encoded == ref, "different borrowed interval")
                    controls[arm]["selected"].append(i)
                else:
                    require(encoded == plain, "changed inline encoding")
                expected = shared.slots[i] if reader.projected and (arm.endswith("scatter")
                            or arm == "immediate") else i
                require(reader.slots[i] == expected, "changed physical placement")
                controls[arm]["logical"].update(DIRECTORY.pack(*reader.entry(i)[:4], len(encoded)))
                controls[arm]["logical"].update(encoded)
        for arm, receipt in controls.items():
            receipt["logical"] = receipt["logical"].hexdigest()
            receipt["magic"] = index[arm].magic.decode("ascii")
    unchanged()
    validate(frames)
    return dict(decoded=logical.hexdigest(), frames=frames, controls=controls,
                predicates=predicates, prefixes=prefix_degrees)


def scan(frames, selected, ordered, prefixes, threshold, cap=256 << 10, page=4096):
    """Physical pages and coalescer requests over explicit key ranges."""
    lengths = [REFERENCE.size if i in selected else f.local for i, f in enumerate(frames)]
    offsets = [None] * len(frames)
    ranks = range(len(frames)) if ordered else sorted(range(len(frames)), key=lambda i: frames[i].physical)
    cursor = HEADER.size
    for i in ranks:
        offsets[i] = cursor
        cursor += lengths[i]
    total = Counter()
    start = 0
    for degree in prefixes:
        end = start + degree
        if degree >= threshold:
            pages = set()
            previous = None
            size = 0
            total["queries"] += 1
            for rank in range(start // BLOCK, (end + BLOCK - 1) // BLOCK):
                n, at = lengths[rank], offsets[rank]
                if at != previous or size + n > cap:
                    total["extents"] += 1
                    size = 0
                size += n
                previous = at + n
                total["primary"] += n
                total["frames"] += 1
                pages.update(range(at // page, (previous - 1) // page + 1))
                if rank in selected:
                    total["donor"] += frames[rank].donor
                    total["requests"] += 1
            total["pages"] += len(pages)
        start = end
    return total
