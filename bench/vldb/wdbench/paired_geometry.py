"""Verify native WDBench prefix boundaries with the independent V5 reader."""
from array import array
from bisect import bisect_left, bisect_right
from contextlib import ExitStack
from dataclasses import dataclass
import json

from audit_pack import STORE, require
from packed_oracle import Index
from packed_terms import lookup
from paired_scope import direct, postings, shape
from prepare import digest
from run import TRIPLES
from verify_frames import BLOCK


def wanted(case):
    """Positional alternatives and the mandatory unfiltered object lists in a request."""
    atoms = direct(case)[0]
    keys = sorted({(p, o) for _, p, o in postings(atoms)})
    objects = sorted({(a[2],) for a in atoms if shape(a) == "VVI"})
    return keys, objects


@dataclass(frozen=True)
class Bounds:
    # Half-open logical row ranks and conservative physical block ranks.
    lo: int
    hi: int
    first: int
    stop: int

    def span(self, trimmed):
        if not trimmed:
            return self.first, self.stop
        if self.lo == self.hi:
            return self.first, self.first
        return self.lo // BLOCK, (self.hi - 1) // BLOCK + 1


def bounds(index, key, read):
    """One or two CRC-checked boundary decodes suffice even for a long prefix."""
    n = len(key)

    def fence(i):
        return index.entry(i)[:n]

    def prefix(row):
        return row[:n]

    first = bisect_left(range(index.blocks), key, key=fence)
    if first == index.blocks:
        return Bounds(index.count, index.count, first, first)
    upper = bisect_right(range(index.blocks), key, lo=first, key=fence)
    left = read(first)
    lo = first * BLOCK + bisect_left(left, key, key=prefix)
    if upper == index.blocks:
        hi = index.count
    else:
        right = left if upper == first else read(upper)
        hi = upper * BLOCK + bisect_right(right, key, key=prefix)
    require(0 <= lo <= hi <= index.count, "nonmonotone logical prefix")
    return Bounds(lo, hi, first, min(upper + 1, index.blocks))


def inspect_order(store, role, identity, words, keys):
    with ExitStack() as stack:
        index = Index(store / role, stack)
        require(index.count == TRIPLES and index.identity == identity
                and index.magic == b"RDFIDX05", "unexpected native order")
        verified, reads = set(), 0

        def read(i):
            nonlocal reads
            reads += 1
            rows = index.read(i)
            verified.add(i)
            return rows

        prefixes, records = {}, []
        for key in sorted(keys):
            if all(w in words for w in key):
                ids = tuple(words[w] for w in key)
                b = prefixes[key] = bounds(index, ids, read)
                records.append([ids, b.lo, b.hi, b.first, b.stop])
        report = dict(identity=index.identity, triples=index.count, frames=index.blocks,
                      prefix_count=len(keys), resolved=len(prefixes), crc_frames=len(verified), crc_reads=reads,
                      empty=sum(b.lo == b.hi for b in prefixes.values()),
                      proof_frame=sum(b.span(False) != b.span(True) for b in prefixes.values()),
                      ranks_sha256=digest(json.dumps(records, separators=(",", ":")).encode()))
        offsets = index.offsets
        offsets.append(index.start)
    return offsets, prefixes, report


def capture(pool, store):
    """Check the frozen four-order manifest. Retain no mapped files after extraction."""
    manifest = (store / "MANIFEST").read_bytes()
    require(digest(manifest) == STORE and not (store / "CURRENT").exists(), "wrong immutable WDBench base")
    require(manifest[:10] == b"RDFSNAP6\x1d\x00" and len(manifest) == 170, "expected four native orders")
    pos, osp = set(), set()
    for case in pool:
        keys, objects = wanted(case)
        pos.update(keys)
        osp.update(objects)
    osp.update((o,) for _, o in pos)
    terms = {w for key in pos | osp for w in key}
    words, identity = lookup(store / "dictionary.unified", terms, allow_absent=True)
    require(bytes.fromhex(identity) == manifest[10:42], "wrong unified dictionary")
    a, left, pos_report = inspect_order(store, "pos", manifest[106:138].hex(), words, pos)
    b, right, osp_report = inspect_order(store, "osp", manifest[138:170].hex(), words, osp)
    for (_, o), span in left.items():
        wildcard = right[o,]
        require(span.hi - span.lo <= wildcard.hi - wildcard.lo, "posting exceeds object list")
    require((store / "MANIFEST").read_bytes() == manifest and not (store / "CURRENT").exists(),
            "snapshot changed during capture")
    return (a, b), (left, right), dict(store=STORE, dictionary=identity, iris=len(terms), resolved=len(words),
                                      pos=pos_report, osp=osp_report)


def small(keys, tables, limit):
    def size(b):
        return b.stop - b.first

    pos, osp = tables
    return {k for k in keys if size(pos[k]) + size(osp[k[1:]]) <= limit}


def sparse(store, tables, proof, limit):
    """Read just the needed fences and independently check the small-key payloads."""
    pos, osp = tables
    manifest = (store / "MANIFEST").read_bytes()
    require(digest(manifest) == STORE and not (store / "CURRENT").exists(), "snapshot changed")
    words, identity = lookup(store / "dictionary.unified", {w for key in set(pos) | set(osp) for w in key})
    require(identity == proof["dictionary"], "dictionary changed")
    selected = small(pos, tables, limit)
    samples = []
    for role, table in zip(("pos", "osp"), tables):
        traces, payloads = {}, {}
        with ExitStack() as stack:
            index = Index(store / role, stack)
            require(index.identity == proof[role]["identity"] and index.magic == b"RDFIDX05",
                    "index changed")
            for key, b in sorted(table.items()):
                fences = array("Q")
                for i in range(b.first - 1, b.stop):
                    fences.extend(index.entry(i)[:3] if i >= 0 else (0, 0, 0))
                traces[key] = fences
            keys = selected if role == "pos" else {k[1:] for k in selected}
            for key in sorted(keys):
                b = table[key]
                for i in range(b.first, b.stop):
                    if i not in payloads:
                        payloads[i] = array("Q", (v for row in index.read(i) for v in row))
        samples.append((traces, payloads))
    require((store / "MANIFEST").read_bytes() == manifest and not (store / "CURRENT").exists(),
            "snapshot changed")
    return words, samples
