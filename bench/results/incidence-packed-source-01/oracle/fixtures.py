"""Independent literal bag joins and a minimal TLSEG001 fixture encoder."""
import hashlib
import itertools
import json
import struct
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

MAX = (1 << 64) - 1
TRUTH = "predicate\tn\tg\tanswer\n"
AUDIT = "predicate\tsubjects\tsingle_in\tsingle_out\tmax_in\tmax_out\tsum_in_sq\tsum_out_sq\tstripes\n"
DEFAULT = 24 << 20


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def words(*values):
    return struct.pack("<" + str(len(values)) + "Q", *values)


def pack(values, stride):
    base = min(v - i * stride for i, v in enumerate(values))
    deltas = [v - i * stride - base for i, v in enumerate(values)]
    width = max(deltas).bit_length()
    payload = sum(v << (i * width) for i, v in enumerate(deltas))
    return base, width, payload.to_bytes(((width * len(values) + 63) // 64) * 8, "little")


def column(values, shift=None):
    n = len(values)
    if not n:
        return words(0, 0, 0)
    if shift is not None:
        block = 1 << shift
        directory = bytearray()
        payload = bytearray()
        for i in range(0, n, block):
            part = values[i:i+block]
            stride = int(all(x < y for x, y in itertools.pairwise(part)))
            anchor, width, body = pack(part, stride)
            directory.extend(words(anchor, (len(payload) // 8 << 8) | stride << 7 | width))
            payload.extend(body)
        return words(n, len(payload) // 8, 128 + shift) + directory + payload
    if n > 1 and all(x == values[0] + i for i, x in enumerate(values)):
        return words(n, values[0], 65)
    base, width, body = pack(values, 0)
    return words(n, base, width) + body


def encode(predicate, edges, paged=False):
    n = len(edges)
    subjects, values = zip(*edges, strict=True)
    objects = sorted(set(values))
    g = len(objects)
    ranks = {obj: i for i, obj in enumerate(objects)}
    labels = [ranks[obj] for obj in values]
    inverse = sorted(range(n), key=labels.__getitem__)
    if inverse == list(range(n)):
        inverse = []
    counts = Counter(values)
    ends = list(itertools.accumulate(counts[obj] for obj in objects))
    axes = [subjects, labels, ends, inverse, objects, range(g), range(1, g+1), []]
    head = b"TLRECT02" + words(1, n, predicate, n, g, 3)
    return [head] + [column(x, (6+i) if paged and i < 5 else None)
                     for i, x in enumerate(axes)]


def image(packets):
    body = bytearray()
    directory = bytearray()
    rows = 0
    for predicate, n, packet in packets:
        directory.extend(words(predicate, n, len(body), len(packet)))
        body.extend(packet)
        rows += n
    return bytes(body + directory + b"TLSEG001" + words(len(packets), rows, len(body)))


def aliases(edges):
    # No alias excludes either of the other two. Rows are distinct before COUNT.
    left = defaultdict(list)
    right = defaultdict(list)
    for s, o in edges:
        left[s].append(o)
        right[o].append(s)
    for x, a in edges:
        for y in left[x]:
            for b in right[y]:
                yield x, a, y, b


def cases():
    for mask in range(1, 512):
        yield mask, [divmod(i, 3) for i in range(9) if (1 << i) & mask]
    # Shared IDs across predicates, duplicate statements, self references.
    yield 700, [(700, 700), (700, 701), (702, 700), (700, 700), (700, 701)]
    yield 701, [(700, 700), (702, 700), (702, 700)]
    # A subject spanning the 64, 128, 256 and 512 row boundaries.
    yield 800, [(1, y) for y in range(519)] + [(s, 1) for s in range(2, 29)]
    yield 801, [(i // 3, (i * 73) % 1031) for i in range(1105)]
    yield 802, [(i, MAX - 3 + (i % 4)) for i in range(129)]
    yield 803, [(i, 2 * i) for i in range(130)]
    yield MAX - 1, [(MAX, MAX), (MAX, 0), (0, MAX), (0, 0)]
    yield MAX, [(MAX, MAX)]


def table(rows, header):
    return (header + "".join("\t".join(map(str, row)) + "\n" for row in rows)).encode("ascii")


def vectors():
    packets, truth, stats = [], [], []
    raw_rows = 0
    for predicate, raw in cases():
        raw_rows += len(raw)
        edges = sorted(set(raw))
        n = len(edges)
        answer = sum(1 for _ in aliases(edges))
        if n <= 9:
            naive = sorted((x, a, y, b) for x, a in edges for x2, y in edges
                           for b, y2 in edges if x == x2 and y == y2)
            check(naive == sorted(aliases(edges)), "alias enumeration")
        inbound = Counter(o for s, o in edges)
        outbound = Counter(s for s, o in edges)
        g = len(inbound)
        truth.append((predicate, n, g, answer))
        stats.append((predicate, len(outbound), sum(d == 1 for d in inbound.values()),
                      sum(d == 1 for d in outbound.values()), max(inbound.values()),
                      max(outbound.values()), sum(d*d for d in inbound.values()),
                      sum(d*d for d in outbound.values())))
        packet = b"".join(encode(predicate, edges, predicate in (800, 801, 802, 803)))
        check(248 <= len(packet) <= 248 + 40*n, "packet extent")
        packets.append((predicate, n, packet))
    def audit(stripe):
        return table((row + ((g+stripe-1)//stripe,)
                      for row, (_, n, g, _) in zip(stats, truth, strict=True)), AUDIT)
    return image(packets), table(truth, TRUTH), audit, {
        "predicates": len(truth), "statements": raw_rows, "triples": sum(r[1] for r in truth),
        "bindings": sum(r[3] for r in truth), "tiny_masks": 511,
    }


def corruptions():
    fields = encode(77, [(1, 4), (1, 9), (2, 4), (3, 9)])
    def packet(i, value):
        bad = list(fields)
        bad[i] = value
        return image([(77, 4, b"".join(bad))])
    good = packet(1, fields[1])
    yield "empty-file", b""
    yield "truncated", good[:-1]
    yield "unknown-footer", good[:-32] + b"TLCRS001" + good[-24:]
    yield "trailing", good + words(0)
    yield "wrong-mode", packet(0, fields[0][:-8] + words(2))
    yield "wrong-n", packet(1, column([1, 1, 2]))
    yield "unknown-code", packet(1, words(4, 1, 133))
    yield "base-overflow", packet(1, words(4, MAX, 65))
    yield "delta-overflow", packet(1, words(4, MAX, 1, 8))
    yield "padding", packet(1, fields[1][:-1] + b"\x80")
    yield "bad-page-origin", packet(1, words(4, 1, 134, 1, 258, 144))
    yield "bad-page-extent", packet(1, words(4, MAX, 134))
    yield "descending-edge", packet(2, column([1, 0, 0, 1]))
    yield "duplicate-edge", packet(1, column([1, 1, 1, 3]))
    yield "label-range", packet(2, column([0, 1, 0, 2]))
    yield "wrong-ends", packet(3, column([1, 4]))
    yield "missing-inverse", packet(4, column([]))
    yield "inverse-range", packet(4, column([0, 2, 1, 4]))
    yield "inverse-order", packet(4, column([2, 0, 1, 3]))
    yield "duplicate-object", packet(5, column([4, 4]))
    yield "singleton", packet(6, column([1, 2]))
    yield "trailing-frame", packet(8, words(0, 0, 0, 0))
    yield "predicate-order", image([(77, 4, b"".join(fields))]*2)


def run(binary, out, graph, answers, audit):
    out.mkdir()
    def execute(name, file, *args, want=None):
        stem = out/name
        result = subprocess.run([str(binary), str(file), *map(str, args)], capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=30)
        stem.with_suffix(".tsv").write_bytes(result.stdout)
        stem.with_suffix(".log").write_bytes(result.stderr)
        stem.with_suffix(".rc").write_text(str(result.returncode) + "\n", encoding="ascii")
        if want is not None:
            check(result.returncode == 0 and (result.stdout, result.stderr) == want, name)
        else:
            check(result.returncode == 1 and not result.stdout
                  and result.stderr.startswith(b"Error: ") and b"panicked" not in result.stderr,
                  name + " did not fail cleanly")
    src = out/"fixture.seg"
    src.write_bytes(graph)
    for stripe in (DEFAULT, 127, 7, 1):
        args = () if stripe == DEFAULT else (stripe,)
        execute("stripe"+str(stripe), src, *args, want=(answers, audit(stripe)))
    empty = out/"empty.seg"
    empty.write_bytes(image([]))
    execute("empty", empty, want=(TRUTH.encode(), AUDIT.encode()))
    for name, raw in corruptions():
        case = out/(name+".seg")
        case.write_bytes(raw)
        execute(name, case)
    execute("zero", src, 0)
    execute("huge", src, DEFAULT+1)
    symlink = out/"link.seg"
    symlink.symlink_to(src.name)
    execute("symlink", symlink)
    symlink.unlink()
    check(src.read_bytes() == graph, "input changed")


def main():
    graph, answers, audit, facts = vectors()
    faults = list(corruptions())
    check(len({raw for name, raw in faults}) == len(faults), "duplicate mutation")
    facts.update(graph_sha256=digest(graph), answers_sha256=digest(answers),
                 audit_sha256=digest(audit(DEFAULT)), graph_mutations=len(faults))
    if len(sys.argv) == 4 and sys.argv[1] == "native":
        run(Path(sys.argv[2]).resolve(strict=True), Path(sys.argv[3]), graph, answers, audit)
        facts.update(native=True, positive=5, negative=len(faults)+3)
    elif sys.argv[1:] != ["offline"]:
        raise ValueError("usage: fixtures.py offline | native BINARY FRESH_DIRECTORY")
    print(json.dumps(facts, sort_keys=True))


if __name__ == "__main__":
    main()
