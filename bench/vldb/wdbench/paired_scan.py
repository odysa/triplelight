"""Issue exact pread requests for a selected native frame mask on a synthetic store."""
from bisect import bisect_left, bisect_right
import json
import os
import struct

from audit_pack import require
from packed_oracle import Index
from packed_terms import term_block
from paired_cover import threshold
from paired_report import signature
from prepare import digest
from run_queries import canonical
from verify_frames import BLOCK, DIRECTORY, HEADER, crc32c, decode


def typed(terms):
    bindings = [{"s": {"type": "uri", "value": t[1:-1].decode("ascii")}} for t in terms]
    return canonical(json.dumps({"head": {"vars": ["s"]}, "results": {"bindings": bindings}}), False)


def catalog(store, manifest, words, key):
    """These fixtures put both key IRIs in the first dictionary block. Charge five exact reads."""
    with (store / "MANIFEST").open("rb", buffering=0) as f:
        require(os.pread(f.fileno(), len(manifest), 0) == manifest, "manifest changed")
    with (store / "dictionary.unified").open("rb", buffering=0) as f:
        fd = f.fileno()
        size = os.fstat(fd).st_size
        header = os.pread(fd, 8, 0)
        count, identity = struct.unpack("<Q32s", os.pread(fd, 40, size - 40))
        require(header == b"RDFDID04" and identity == manifest[10:42] and count <= size - 48,
                "invalid synthetic dictionary")
        directory = os.pread(fd, count, size - 40 - count)
        require(len(directory) == count and digest(header + directory) == identity.hex(),
                "dictionary directory read failed")
        offset, length = struct.unpack_from("<QI", directory, 4)
        name = struct.unpack_from("<I", directory, 28)[0]
        require(offset == 8 and length <= size - 48 - count, "invalid first dictionary block")
        payload = os.pread(fd, length, offset)
        require(len(payload) == length and digest(payload) == directory[32 + name:64 + name].hex(),
                "dictionary keys read failed")
        terms = term_block(payload, 1)
        require(tuple(terms[w] for w in words) == key, "synthetic keys are not in the first block")
    return dict(manifest=len(manifest), directory=count, key_block=length, header=8, footer=40,
                bytes=len(manifest) + count + length + 48, calls=5)


def slices(widths, chosen, cap):
    start = used = 0
    for i, (width, pay) in enumerate(zip(widths, chosen, strict=True)):
        require(0 < width <= cap, "unreadable frame")
        if used and (not pay or used + width > cap):
            yield start, i, used
            used = 0
        if pay:
            if not used:
                start = i
            used += width
    if used:
        yield start, len(chosen), used


class Role:
    def __init__(self, store, stack, role, key, manifest, version):
        self.role = role
        self.key = key
        name = ("pos", "osp")[role]
        self.index = index = Index(store / name, stack)
        require(index.magic == version and bytes.fromhex(index.identity) == manifest[106 + 32*role:138 + 32*role],
                "wrong order snapshot")
        prefix = key if role == 0 else key[1:]
        needed = set()

        def entry(i):
            needed.add(i)
            return index.entry(i)

        def fence(i):
            return entry(i)[:len(prefix)]

        ranks = range(index.blocks)
        self.first = bisect_left(ranks, prefix, key=fence)
        stop = min(index.blocks, bisect_right(ranks, prefix, lo=self.first, key=fence) + 1)
        low = entry(self.first - 1)[:3] if self.first else (0, 0, 0)
        require(threshold(low, key, role) == 0, "invalid lower fence")
        self.column = []
        for rank in range(self.first, stop):
            frame = entry(rank)
            self.column.append((threshold(frame[:3], key, role), frame[4]))
        self.descriptors = len(needed) * DIRECTORY.size

    def metadata(self):
        index = self.index
        return dict(identity=index.identity, frames=index.blocks, candidates=len(self.column),
                    first=self.first, offset=index.offsets[self.first], fences=self.column,
                    directory=HEADER.size + index.blocks * DIRECTORY.size + 32,
                    candidate_directory=self.descriptors, offsets=index.blocks * index.offsets.itemsize)

    def reopen(self):
        """Check the whole directory with two explicit reads. The payload cap is separate."""
        index = self.index
        with index.path.open("rb", buffering=0) as file:
            header = os.pread(file.fileno(), HEADER.size, 0)
            directory = os.pread(file.fileno(), len(index.data) - index.start, index.start)
        require(digest(header + directory[:-32]) == directory[-32:].hex() == index.identity,
                "read directory differs")
        return len(header) + len(directory)

    def issue(self, chosen, cap):
        """One pread per contiguous run segment. No retry on a short read."""
        index = self.index
        requests = []
        subjects = []
        if not any(chosen):
            return requests, subjects
        p, o = self.key
        widths = (width for _, width in self.column)
        with index.path.open("rb", buffering=0) as file:
            for start, stop, size in slices(widths, chosen, cap):
                offset = index.offsets[self.first + start]
                block = os.pread(file.fileno(), size, offset)
                require(len(block) == size, "incomplete positional call")
                requests.append((self.role, offset, size, digest(block)))
                position = 0
                for i in range(self.first + start, self.first + stop):
                    entry = index.entry(i)
                    length = entry[4]
                    part = block[position:position + length]
                    require(len(part) == length and crc32c(part) == entry[3], "bad frame payload")
                    count = min(BLOCK, index.count - i * BLOCK)
                    rows = decode(part, count, index.adaptive)
                    previous = index.entry(i - 1)[:3] if i else (0, 0, 0)
                    require(previous < rows[0] and rows[-1] == entry[:3]
                            and all(a < b for a, b in zip(rows, rows[1:])), "invalid payload order")
                    for x, y, z in rows:
                        if self.role == 0 and (x, y) == (p, o):
                            subjects.append(z)
                        if self.role == 1 and (x, z) == (o, p):
                            subjects.append(y)
                    position += length
                require(position == len(block), "unconsumed read data")
        return requests, subjects


def measure(orders, masks, metadata, cap, call, reference, common):
    require(all(r in metadata or not any(masks[r]) for r in (0, 1)), "missing role metadata")
    opened = sum(orders[r].reopen() for r in metadata)
    descriptors = sum(orders[r].descriptors for r in metadata)
    requests = []
    rows = []
    for order, chosen in zip(orders, masks, strict=True):
        calls, hits = order.issue(chosen, cap)
        requests.extend(calls)
        rows.append(hits)
    left, right = rows
    if 0 in metadata:
        high = [x for x, _ in orders[0].column]
        owned = [s for s in right if not masks[0][bisect_left(high, s)]]
    else:
        owned = right
    expected, terms, answer = reference
    values = sorted(left + owned)
    require(values == expected, "wrong subject IDs")
    require(typed(terms[s] for s in values) == answer, "wrong typed bag")
    amount = sum(req[2] for req in requests)
    warm = amount + call * len(requests)
    role_open = warm + opened + call * 2 * len(metadata)
    return dict(payload=amount, calls=len(requests), warm=warm, directory_bytes=opened,
                directory_calls=2 * len(metadata), role_open=role_open,
                with_open=role_open + common["bytes"] + call * common["calls"],
                role_touched=descriptors + 8 * len(requests), frames=[sum(mask) for mask in masks],
                duplicate_rows=len(right) - len(owned), rows=len(values), masks=[m.hex() for m in masks],
                requests=requests, requests_sha256=signature(requests))
