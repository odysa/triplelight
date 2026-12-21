"""Independent RDFDID04 decoding and isolated blank-node bag normalization."""

from collections import defaultdict
import hashlib
import json
import mmap
import re
import struct

from audit_pack import require


def term_block(payload, kind):
    """One front-coded dictionary block with canonical unsigned LEB128."""
    limit = (16 << 20) + 8192
    require(kind in (1, 2, 3), "unknown term kind")
    require(3 <= len(payload) <= limit, "term block dimensions")
    if payload[0] == 1:
        require(kind in (1, 3), "invalid compressed term kind")
        from compression import zstd
        decoder = zstd.ZstdDecompressor()
        try:
            raw = decoder.decompress(payload[1:], max_length=limit + 1)
        except zstd.ZstdError as exc:
            raise ValueError("invalid compressed term frame") from exc
        require(decoder.eof and not decoder.unused_data and 2 <= len(raw) <= limit, "invalid compressed term frame")
        payload = b"\0" + raw
    require(payload[0] == 0, "unknown term block codec")
    count = int.from_bytes(payload[1:3], "little")
    require(0 < count <= 256, "dictionary count")
    at = 3

    def number():
        nonlocal at
        out = 0
        for shift in range(0, 64, 7):
            require(at < len(payload), "truncated varint")
            b = payload[at]
            at += 1
            require(shift < 63 or b <= 1, "overflowing varint")
            out |= (b & 127) << shift
            if b < 128:
                require(not shift or b, "noncanonical varint")
                return out
        raise ValueError("unterminated varint")

    ident, previous = 0, b""
    entries = {}
    for _ in range(count):
        delta, common, length = number(), number(), number()
        ident += delta
        require(delta > 0 and ident >> 60 == kind, "invalid term ID")
        require(common <= len(previous) and at + length <= len(payload), "invalid term length")
        text = previous[:common] + payload[at:at + length]
        require(text.startswith({1: b"<", 2: b"_:", 3: b'"'}[kind])
                and text > previous and len(text) <= 16 << 20, "invalid term order")
        entries[text] = ident
        previous = text
        at += length
    require(at == len(payload), "trailing dictionary data")
    return entries


def lookup(path, words, reverse=False, *, allow_absent=False):
    """Check the directory hash and the selected block hashes, never expose terms."""
    require(type(allow_absent) is bool and not (allow_absent and reverse), "absence requires IRI lookup")
    todo = sorted(words, reverse=True)
    if reverse:
        require(all(i >> 60 in (1, 2, 3) for i in todo), "non-dictionary ID")
    else:
        require(todo and all(w.startswith(b"<") and w.endswith(b">") for w in todo), "requires IRI constants")
    with path.open("rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
        require(data[:8] == b"RDFDID04" and len(data) >= 52, "unsupported dictionary")
        size, identity = struct.unpack_from("<Q32s", data, len(data) - 40)
        start = len(data) - 40 - size
        require(start >= 8 and size >= 4, "invalid dictionary footer")
        checksum = hashlib.sha256(data[:8])
        with memoryview(data)[start:-40] as directory:
            checksum.update(directory)
        require(checksum.digest() == identity, "dictionary directory checksum")
        count, = struct.unpack_from("<I", data, start)
        pos, offset, last_id, last_text = start + 4, 8, 0, b""
        resolved = {}
        for _ in range(count):
            address, length, width = struct.unpack_from("<QII", data, pos)
            high, = struct.unpack_from(">Q", data, pos + 16)
            n, = struct.unpack_from("<I", data, pos + 24)
            pos += 28
            require(width == 8 and address == offset and length >= 3 and offset + length <= start
                    and high > last_id and pos + n + 32 <= len(data) - 40, "invalid dictionary entry")
            kind = high >> 60
            if allow_absent:
                require(kind in (1, 2, 3), "unexpected dictionary kind")
            if kind != last_id >> 60:
                last_text = b""
            if kind == 1 or reverse and kind in (2, 3):
                text = data[pos:pos + n]
                require(text > last_text, "invalid dictionary order")
                fence = high if reverse else text
                if todo and todo[-1] <= fence:
                    payload = data[offset:offset + length]
                    require(hashlib.sha256(payload).digest() == data[pos + n:pos + n + 32], "term block checksum")
                    block = term_block(payload, kind)
                    require(next(reversed(block)) == text and block[text] == high
                            and next(iter(block)) > last_text and min(block.values()) > last_id, "bad term fence")
                    if reverse:
                        block = {i: text for text, i in block.items()}
                    while todo and todo[-1] <= fence:
                        term = todo.pop()
                        if term in block:
                            resolved[term] = block[term]
                        else:
                            require(allow_absent, "missing constant")
                last_text = text
            pos += n + 32
            offset += length
            last_id = high
        # Any outstanding IRI sorts above the last directory fence.
        require((not todo or allow_absent) and pos == len(data) - 40 and offset == start, "incomplete dictionary")
        return resolved, identity.hex()


def binding(ident, raw):
    """Parse the serializer's JSON-compatible string escapes and RDF suffix."""
    text = raw.decode("utf-8")
    if ident >> 60 == 1:
        require(text.startswith("<") and text.endswith(">") and "\\" not in text, "unsupported IRI")
        return {"type": "uri", "value": text[1:-1]}
    require(ident >> 60 == 3 and text.startswith('"'), "expected literal")
    value, pos = json.JSONDecoder().raw_decode(text)
    result = {"type": "literal", "value": value}
    suffix = text[pos:]
    if suffix.startswith("@"):
        require(re.fullmatch(r"@[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*", suffix), "bad language tag")
        result["xml:lang"] = suffix[1:]
    elif suffix:
        require(re.fullmatch(r"\^\^<[^<>]+>", suffix), "bad datatype")
        if suffix[3:-1] != "http://www.w3.org/2001/XMLSchema#string":
            result["datatype"] = suffix[3:-1]
    return result


def typed(head, bag, terms):
    """Hash the typed multiset. Only rows with at most one blank label are supported."""
    compact = dict(sort_keys=True, separators=(",", ":"))
    signatures = defaultdict(list)
    bindings = []
    for pair in bag:
        row = {}
        blank = None
        for name, ident in zip(head, pair, strict=True):
            if ident >> 60 == 2:
                require(blank in (None, ident), "row contains distinct blank nodes")
                blank = ident
                row[name] = {"type": "bnode"}
            else:
                row[name] = binding(ident, terms[ident])
        if blank is not None:
            signatures[blank].append(json.dumps(row, **compact))
        bindings.append((blank, row))
    ordered = sorted(signatures, key=lambda x: sorted(signatures[x]))
    names = {blank: f"b{i}" for i, blank in enumerate(ordered)}
    rows = []
    for blank, row in bindings:
        if blank is not None:
            for item in row.values():
                if item["type"] == "bnode":
                    item["value"] = names[blank]
        rows.append(json.dumps([row[k] for k in sorted(head)], **compact).encode())
    result = hashlib.sha256(json.dumps(sorted(head)).encode())
    for row in sorted(rows):
        result.update(b"\n" + row)
    return [len(rows), result.hexdigest()]
