"""Compare packed and unpacked versions of the same immutable snapshot.

Check every fence, logical ordinal, checksum, frame and decompressed term
block. Compressed term blocks need libzstd 1.4 or newer.
Run native verify on each store as a separate check of graph semantics.
"""
import argparse
from contextlib import contextmanager
import ctypes
import ctypes.util
from functools import lru_cache
from hashlib import sha256
import json
import mmap
from pathlib import Path
import struct

PACKED = {b"RDFIDX05": b"RDFIDX07", b"RDFIDX06": b"RDFIDX08",
          b"RDFPOS01": b"RDFPOS13", b"RDFPOS02": b"RDFPOS14"}
ORDERS = ("spo", "pso", "osp", "pos", "sop", "ops")
HEADER = struct.Struct("<8sQQ")
FENCE = struct.Struct("<QQQIII")
PAGE = struct.Struct("<5Q5B")
MASK = (1 << 64) - 1
LIMIT = 16 * (1 << 20) + 8192


def check(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def mapped(path):
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        yield data


def check_digest(data, prefix, start, stop):
    digest = sha256(data[:prefix])
    with memoryview(data)[start:stop] as body:
        digest.update(body)
    check(digest.digest() == data[-32:], "header or directory corrupted")


def page_values(data, n):
    """Read the first lane as lengths, without materializing cumulative ends."""
    check(len(data) >= PAGE.size, "short page")
    header = PAGE.unpack_from(data)
    offset = PAGE.size
    lanes = []
    for k, flag in enumerate(header[5:]):
        bits = flag & 127
        bound = 13 if not k else 32 if k == 4 else 64
        check(bits <= bound and (flag < 128 or k in (1, 2, 3)), "bad fence width")
        size = (bits * n + 7) // 8
        stream = int.from_bytes(data[offset:offset+size], "little")
        offset += size
        check(stream.bit_length() <= bits * n, "bad page padding")
        values = [(stream >> (i * bits)) & ((1 << bits) - 1) for i in range(n)]
        if k == 0:
            check(values[0] == 0, "bad first length code")
            values[0] = header[0]
            check(0 < min(values) <= max(values) <= 27 + 24 * 256, "bad payload length")
        else:
            values = [v + header[k] for v in values]
            check(0 < min(values) <= max(values) <= MASK, "bad offset")
            if flag >= 128:
                values = [(v >> 4) | ((v & 15) << 60) for v in values]
        lanes.append(values)
    check(offset == len(data), "bad page length")
    return zip(*lanes, strict=True)


def audit_pages(before, after, start, n):
    pos = raw = start
    for first in range(0, n, 256):
        count = min(n - first, 256)
        size = struct.unpack_from("<H", after, pos)[0]
        pos += 2
        page = page_values(after[pos:pos+size], count)
        pos += size
        for length, a, b, c, slot in page:
            crc = struct.unpack_from("<I", after, pos)[0]
            actual = (a, b, c, crc, length, slot - 1)
            check(actual == FENCE.unpack_from(before, raw), "physical fence changed")
            pos += 4
            raw += FENCE.size
    check(pos == len(after) - 40 and raw == len(before) - 32, "trailing page data")


def audit_index(before, after, compact):
    magic, n, width = HEADER.unpack_from(before)
    blocks = (n + 255) // 256
    check(magic in PACKED and width == 256, "expected plain CRC directory")
    start = len(before) - blocks * FENCE.size - 32
    check(start >= HEADER.size, "short index")
    expected = PACKED[magic] if compact and blocks >= 32 else magic
    check(HEADER.unpack_from(after) == (expected, n, width), "wrong version")
    check_digest(before, 24, start, -32)
    check_digest(after, 24, start, -32)
    payload = sha256()
    for pos in range(24, start, 1 << 20):
        stop = min(start, pos + (1 << 20))
        data = before[pos:stop]
        check(data == after[pos:stop], "different block data")
        payload.update(data)
    if magic == expected:
        check(len(before) == len(after) and before[-32:] == after[-32:], "unpacked index changed")
    else:
        size = struct.unpack_from("<Q", after, len(after) - 40)[0]
        check(size == len(after) - start - 32 and size < blocks * FENCE.size, "bad packed length")
        audit_pages(before, after, start, blocks)
    return dict(frames=blocks, triples=n, payload_sha256=payload.hexdigest(), magic=expected.decode(),
                directory_before=len(before)-start-32, directory_after=len(after)-start-32)


@lru_cache(maxsize=1)
def zstd():
    library = ctypes.util.find_library("zstd")
    check(library is not None, "libzstd is required to inspect compressed dictionaries")
    lib = ctypes.CDLL(library)
    src = (ctypes.c_char_p, ctypes.c_size_t)
    lib.ZSTD_findFrameCompressedSize.argtypes = src
    lib.ZSTD_findFrameCompressedSize.restype = ctypes.c_size_t
    lib.ZSTD_getFrameContentSize.argtypes = src
    lib.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
    lib.ZSTD_decompress.argtypes = (ctypes.c_void_p, ctypes.c_size_t, *src)
    lib.ZSTD_decompress.restype = ctypes.c_size_t
    return lib


def lean(data):
    check(2 <= len(data) <= LIMIT + 1 and data[0] in (0, 1), "bad dictionary payload")
    if data[0] == 0:
        return data[1:]
    lib = zstd()
    src = data[1:]
    check(lib.ZSTD_findFrameCompressedSize(src, len(src)) == len(src), "invalid dictionary frame")
    size = lib.ZSTD_getFrameContentSize(src, len(src))
    # The bulk encoder writes the uncompressed size in every frame.
    # Reject the two out-of-range zstd sentinels before allocating.
    check(2 <= size <= LIMIT, "invalid dictionary expansion size")
    dst = ctypes.create_string_buffer(size)
    check(lib.ZSTD_decompress(dst, size, src, len(src)) == size, "invalid zstd block")
    return dst.raw


def term_blocks(data):
    check(data[:8] == b"RDFDID04", "unsupported dictionary version")
    start = len(data) - 40 - struct.unpack_from("<Q", data, len(data) - 40)[0]
    check(8 <= start <= len(data) - 44, "bad dictionary size")
    check_digest(data, 8, start, -40)
    count = struct.unpack_from("<I", data, start)[0]
    pos, previous = start + 4, 8
    for _ in range(count):
        offset, length, keylen = struct.unpack_from("<QII", data, pos)
        check(offset == previous and offset+length <= start and keylen == 8, "bad entry")
        key = data[pos+16:pos+24]
        size = struct.unpack_from("<I", data, pos+24)[0]
        pos += 28
        check(size <= LIMIT and pos + size + 32 <= len(data)-40, "bad last key")
        last = data[pos:pos+size]
        payload = data[offset:offset+length]
        pos += size
        check(sha256(payload).digest() == data[pos:pos+32], "term block checksum")
        yield key, last, payload
        previous = offset + length
        pos += 32
    check(previous == start and pos == len(data)-40, "dictionary has gaps")


def audit_terms(before, after, iri):
    digest = sha256()
    blocks = terms = changed = iri_blocks = iri_terms = 0
    previous = b""
    for left, right in zip(term_blocks(before), term_blocks(after), strict=True):
        blocks += 1
        key, last, data = left
        check(previous < key and (key, last) == right[:2], "changed or invalid term boundary")
        previous = key
        block = lean(data)
        count = struct.unpack_from("<H", block)[0]
        check(0 < count <= 256, "invalid term count")
        terms += count
        is_iri = key[0] >> 4 == 1
        if is_iri:
            iri_blocks += 1
            iri_terms += count
        if data != right[2]:
            changed += 1
            check(iri and is_iri and data[0] == 0 and right[2][0] == 1, "unexpected term codec")
            check(len(right[2]) < len(data) and block == lean(right[2]), "changed or larger term block")
        digest.update(key)
        digest.update(struct.pack("<II", len(last), len(block)))
        digest.update(last)
        digest.update(block)
    return dict(blocks=blocks, terms=terms, iri_blocks=iri_blocks, iri_terms=iri_terms,
                iri_changes=changed, before=len(before), after=len(after), saved_bytes=len(before)-len(after),
                lean_sha256=digest.hexdigest())


def compare_iri(reference: Path, candidate: Path) -> dict[str, int | str]:
    """Compare complete dictionaries in store directories, allowing only profitable IRI packing."""
    with mapped(reference/"dictionary.unified") as a, mapped(candidate/"dictionary.unified") as b:
        return audit_terms(a, b, True)


def verify(source, candidate, *, compact, iri):
    names = {f.name for f in source.iterdir()}
    check(names == {f.name for f in candidate.iterdir()}, "different snapshot files")
    check(any(names == set(ORDERS[:n]) | {"MANIFEST", "dictionary.unified"} for n in (4, 6)),
          "expected four or six permutations")
    orders = {}
    for name in ORDERS:
        if name in names:
            with mapped(source/name) as a, mapped(candidate/name) as b:
                orders[name] = audit_index(a, b, compact)
    triples = {order["triples"] for order in orders.values()}
    check(len(triples) == 1, "inconsistent triple count")
    with mapped(source/"dictionary.unified") as a, mapped(candidate/"dictionary.unified") as b:
        terms = audit_terms(a, b, iri)
    sizes = [sum((root/name).stat().st_size for name in names) for root in [source, candidate]]
    saved = sum(r["directory_before"]-r["directory_after"] for r in orders.values())
    check(sizes[0]-sizes[1] == saved + terms["before"] - terms["after"], "store accounting drift")
    return dict(triples=triples.pop(), orders=orders, dictionary=terms, store_before=sizes[0], store_after=sizes[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plain", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--iri", action="store_true")
    parser.add_argument("--terms-only", action="store_true")
    args = parser.parse_args()
    result = compare_iri(args.plain, args.candidate) if args.terms_only else verify(
        args.plain, args.candidate, compact=args.compact, iri=args.iri)
    print(json.dumps(result, indent=2))
