"""Independent all-IRI V5 reconstruction for the generated workspace study."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import struct
import sys

from role_checks import require
from role_release import DOMAINS, FILES, digest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_frames import crc32c


BLOCK = 256
MAX = (1 << 64) - 1


def nt():
    for key, domain in DOMAINS.items():
        for i in domain:
            name = f"<urn:k{i}>"
            yield ("<urn:source>", "<urn:reverse>", name) if key == "reverse" else (
                name, f"<urn:{key}>", "<urn:tag>")
    for i in range(8193):
        for j in range(i % 4):
            yield f"<urn:k{i}>", "<urn:w>", f"<urn:l{j}>"


def frame(rows):
    """Same IRI tag throughout, so rotating IDs never narrows their span."""
    base, widths, body = [], [], bytearray()
    for i, column in enumerate(zip(*rows)):
        start = min(column)
        base.append(start)
        offsets = ([0] + [b - a for a, b in zip(column, column[1:])] if not i
                   else [v - start for v in column])
        width = max(offsets).bit_length()
        widths.append(width)
        bits = sum(value << (j * width) for j, value in enumerate(offsets))
        body.extend(bits.to_bytes((width * len(rows) + 7) // 8, "little"))
    return struct.pack("<QQQBBB", *base, *widths) + body


def verify(rows, stamp):
    header = struct.pack("<8sQQ", b"RDFIDX05", len(rows), BLOCK)
    data, directory = bytearray(header), bytearray()
    sizes = []
    for start in range(0, len(rows), BLOCK):
        block = rows[start:start + BLOCK]
        physical = frame(block)
        data.extend(physical)
        sizes.append(len(physical))
        directory.extend(struct.pack("<QQQIQ", *block[-1], crc32c(physical), len(physical)))
    data.extend(directory)
    data.extend(sha256(header + directory).digest())
    require(stamp == dict(sha256=sha256(data).hexdigest(), bytes=len(data)), "index reconstruction")
    return sizes


@dataclass(frozen=True)
class Prefix:
    order: str
    start: int
    end: int
    values: tuple[int, ...]
    rows: int

    def frame(self, absolute):
        return self.order, absolute // BLOCK

    def bounds(self):
        # Directory lower bounds for the prefix and its strict successor.
        positions = [self.start] + ([self.end] if self.end < self.rows else [])
        return {self.frame(i) for i in positions}

    def edges(self):
        return {self.frame(self.start), self.frame(self.end - 1)}

    def partial(self):
        return {self.frame(i) for i in (self.start, self.end) if i < self.rows and i % BLOCK}

    def frames(self):
        return {(self.order, i) for i in range(self.start // BLOCK, (self.end + BLOCK - 1) // BLOCK)}

    def exact(self, candidates):
        """Both binary-search results can require a different frame for a matching fence."""
        touched = set()
        for key in candidates:
            for find in (bisect_left, bisect_right):
                rank = self.start + find(self.values, key)
                if rank < self.rows:
                    touched.add(self.frame(rank))
        return touched

    def select(self, candidates):
        """Compute owners per ID. No assumptions about mask rank estimates here."""
        indices = (bisect_left(self.values, k) for k in candidates)
        mixed = self.end < self.rows and self.end % BLOCK
        return {self.frame(self.start + j) for j in indices if j < len(self.values) or mixed}

    def words(self, candidates):
        """Separately compute the compressed kernel's closed windows from word endpoints."""
        masks = {}
        for key in candidates:
            word, bit = divmod(key, 64)
            masks[word] = masks.get(word, 0) | (1 << bit)
        fences = [self.values[min((i + 1) * BLOCK, self.end) - self.start - 1]
                  for _, i in sorted(self.frames())]
        # A mixed trailing frame's directory fence belongs to the *next*
        # prefix. It remains a possible owner for every larger candidate.
        if self.end < self.rows and self.end % BLOCK:
            fences[-1] = MAX
        touched = set()
        for word, mask in masks.items():
            base = word * 64
            lo = bisect_left(fences, base + (mask & -mask).bit_length() - 1)
            hi = bisect_left(fences, base + mask.bit_length() - 1)
            touched.update((self.order, self.start // BLOCK + j) for j in range(lo, min(hi + 1, len(fences))))
        return touched


class Layout:
    """Recover the complete index bytes including V5 headers, frames, directories and digests."""
    def __init__(self, snapshot):
        triples = list(nt())
        encoded = "".join(" ".join(t) + " .\n" for t in triples).encode()
        require(sha256(encoded).hexdigest() == snapshot["graph"] and len(triples) == snapshot["triples"]
                and digest(snapshot["files"]) == FILES, "graph reconstruction")
        terms = sorted({value for row in triples for value in row})
        ids = {value: (1 << 60) + i for i, value in enumerate(terms)}
        self.prefixes = {}
        self.lengths = {}
        for order in ("spo", "pos", "pso", "osp"):
            permutation = ["spo".index(c) for c in order]
            rows = sorted(tuple(ids[t[i]] for i in permutation) for t in triples)
            sizes = verify(rows, snapshot["files"][order])
            self.lengths.update({(order, i): n for i, n in enumerate(sizes)})
            for key in DOMAINS:
                if order != ("spo" if key == "reverse" else "pos"):
                    continue
                keys = ("source", key) if key == "reverse" else (key, "tag")
                pair = tuple(ids[f"<urn:{k}>"] for k in keys)
                a = bisect_left(rows, (*pair, 0))
                b = bisect_right(rows, (*pair, MAX))
                values = tuple(row[2] for row in rows[a:b])
                require(len(values) == len(DOMAINS[key]), "wrong posting width")
                self.prefixes[key] = Prefix(order, a, b, values, len(rows))

    def bytes(self, ranks):
        return sum(self.lengths[rank] for rank in ranks)
