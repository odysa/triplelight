"""Construct a mixed-codec container and compare both readers against exact references."""

from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROW = struct.Struct("<QQQ")
EXTENT = struct.Struct("<QQQQ")
FOOTER = struct.Struct("<8sQQQ")
HEADER = struct.Struct("<8sQQ")
MAX = 2**64 - 1


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def invoke(binary, root, *args, refuse=False):
    proc = subprocess.run(
        [str(binary), *map(str, args)], cwd=root, input=b"", stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False, timeout=30,
    )
    require(not list(root.glob(".rect-*.tmp")), "stage leak")
    if refuse:
        require(proc.returncode == 1 and proc.stderr.startswith(b"Error: "),
                ("unexpected refusal status", args, proc.returncode, proc.stderr[:200]))
        require(not (root / "rejected").exists(), "rejected target published")
        return None
    require(proc.returncode == 0, ("unexpected error", args, proc.stderr[:400]))
    if args[0] == "segment":
        summary = json.loads(proc.stderr)
        require(summary["ok"] and summary["command"] == args[1], "command identity")
    return proc.stdout


def raw(triples):
    return b"".join(ROW.pack(*row) for row in triples)


def frame_info(data, start):
    # Walk only the structural column headers, independently of the Rust parser.
    offset = start + 56
    codes = set()
    paged = []
    for _ in range(8):
        count, base, code = ROW.unpack_from(data, offset)
        codes.add(code)
        if code <= 64:
            words = (count * code + 63) // 64
        elif code == 65:
            words = 0
        else:
            require(134 <= code <= 138, "unknown page code")
            page = 1 << (code - 128)
            paged.append(offset)
            words = base + 2 * ((count + page - 1) // page)
        offset += 24 + 8 * words
    return offset, codes, paged


def fixture(root, previous):
    codecs = ["plain", "unit", *(f"page-{h}" for h in range(6, 11)), "auto"]
    roles = {}
    frames = {}
    source = root / "input"
    target = root / "frame"
    for i, codec in enumerate([*codecs, "auto"]):
        if i == len(codecs):
            p = MAX
            part = [(p, 5, 7)]
        else:
            p = 2**60 + 100 + i
            n = 8195 if i == 0 else 4097
            def key(x):
                return (x // 1024) << 58 | (x % 1024)
            d = n if i % 2 == 0 else 257
            part = [(p, key(j), key(j*17 % d)) for j in range(n)]
        roles[p] = part
        source.write_bytes(raw((s, k, o) for k, s, o in part))
        invoke(previous, root, "build", "dual-ranked", source, target, codec)
        frames[p] = target.read_bytes()
        target.unlink()

    triples = [triple for group in roles.values() for triple in group]
    require(triples == sorted(set(triples)), "bad fixture order")
    start = 0
    entries = []
    payload = b"".join(frames.values())
    codes = set()
    pages = []
    for p, body in frames.items():
        stop, flags, offsets = frame_info(payload, start)
        require(stop == start + len(body), "wire length")
        codes.update(flags)
        pages.extend(offsets)
        entries.append((p, len(roles[p]), start, len(body)))
        start = stop
    require({65, 134, 135, 136, 137, 138}.issubset(codes), codes)
    require(entries[0][3] > 65536, "first frame too small")
    table = b"".join(EXTENT.pack(*e) for e in entries)
    footer = FOOTER.pack(b"TLSEG001", len(entries), len(triples), start)
    return triples, entries, frames, payload + table + footer, sorted(codes), pages


def mutations(data, entries, pages):
    start = len(data) - (len(entries) + 1) * 32
    second = entries[1][2]
    last = entries[-1][2]
    # Each shifted boundary is still gapless and aligned. A reader must
    # reject it without absorbing any word from the next logical frame.
    for delta in (-8, 8):
        broken = bytearray(data)
        for offset, new in ((start+24, entries[0][3]+delta), (start+48, second+delta),
                            (start+56, entries[1][3]-delta)):
            struct.pack_into("<Q", broken, offset, new)
        yield ("short-first-frame" if delta < 0 else "long-first-frame"), broken
    for label, offset, value in [
        ("image-kind", 0, 0), ("predicate-count", 8, 2), ("total", 16, MAX),
        ("nested-id", 24, MAX), ("nested-count", 32, MAX), ("groups", 40, 0),
        ("layout", 48, 1), ("column-count", 56, MAX), ("width", 72, 79),
        ("page-count", pages[0]+8, MAX), ("page-width", pages[0]+32, 127),
        ("page-offset", pages[-1]+32, 256), ("last-count", last+32, 0),
        ("late-width", last+72, MAX), ("transposed-order", start+32, entries[0][0]),
        ("first-offset", start+16, 8), ("unaligned", start+24, entries[0][3]+1),
        ("footer", len(data)-32, 0), ("extent-count", len(data)-24, MAX),
        ("row-sum", len(data)-16, 2), ("directory-offset", len(data)-8, MAX),
    ]:
        broken = bytearray(data)
        struct.pack_into("<Q", broken, offset, value)
        yield label, broken
    yield "truncated", data[:-1]
    yield "extra", data + b"!"


def verify(root, previous, candidate):
    triples, entries, frames, data, codes, pages = fixture(root, previous)
    file = root / "graph"
    file.write_bytes(data)
    streams = {
        "PSO": raw(triples),
        "POS": raw(sorted((p, o, s) for p, s, o in triples)),
    }
    selected = [entries[i] for i in (0, 3, 6, -1)]
    ids = ",".join(str(e[0]) for e in reversed(selected))
    body = HEADER.pack(b"TLRECT02", len(selected), sum(e[1] for e in selected))
    body += b"".join(frames[e[0]][24:] for e in selected)
    summary = None
    target = root / "projection"
    for binary in (previous, candidate):
        report = invoke(binary, root, "segment", "check", file)
        if summary is None:
            summary = report
        require(report == summary, "directory accounting drift")
        for e, raw_line in zip(entries, report.splitlines(), strict=True):
            item = json.loads(raw_line)
            require((int(item["predicate"]), item["rows"], item["offset"], item["length"]) == e,
                    "wrong extent")
        for order, expected in streams.items():
            out = invoke(binary, root, "segment", "read", file, order)
            require(out == expected, ("wrong traversal", order))
        invoke(binary, root, "segment", "extract", file, ids, target)
        require(target.read_bytes() == body, "projection changed packed words")
        target.unlink()

    bad = []
    for label, mutation in mutations(data, entries, pages):
        require(mutation != data, ("ineffective mutation", label))
        file.write_bytes(mutation)
        for binary in (previous, candidate):
            invoke(binary, root, "segment", "check", file, refuse=True)
            if label in ("late-width", "last-count", "short-first-frame", "long-first-frame"):
                invoke(binary, root, "segment", "read", file, "POS", refuse=True)
                invoke(binary, root, "segment", "extract", file, ids, "rejected", refuse=True)
        bad.append(label)

    # A well-formed payload can represent another graph. Structural
    # admission cannot prove that a separately recorded hash still agrees.
    changed = bytearray(data)
    struct.pack_into("<Q", changed, entries[-1][2]+64, 6)
    file.write_bytes(changed)
    alternative = raw(triples[:-1] + [(MAX, 6, 7)])
    require(alternative != streams["PSO"], "ineffective key edit")
    for binary in (previous, candidate):
        require(invoke(binary, root, "segment", "check", file) == summary,
                "same lengths should pass")
        require(invoke(binary, root, "segment", "read", file, "PSO") == alternative,
                "wrong accepted key edit")
    return dict(rows=len(triples), predicates=len(entries), bytes=len(data), codes=codes,
                page_columns=len(pages), rejected=bad, segmented=sha256(data).hexdigest(),
                projection=sha256(body).hexdigest(), edited=sha256(alternative).hexdigest(),
                streams={k: sha256(v).hexdigest() for k,v in streams.items()})


def main(previous, candidate):
    with TemporaryDirectory() as directory:
        result = verify(Path(directory), Path(previous).resolve(strict=True),
                        Path(candidate).resolve(strict=True))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
