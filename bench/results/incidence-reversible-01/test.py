"""Independent numeric tuple oracle and fail-closed archive tests."""

from pathlib import Path
from struct import pack
import hashlib
import io
import subprocess
import sys

if not __debug__:
    raise RuntimeError("enable assertions")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger
import replay as run
import audit

MASK = (1 << 64) - 1


def independent(graph):
    streams = {}
    for order in run.ORDERS:
        b = bytearray()
        for p, pairs in sorted(graph.items()):
            triples = [(p, s, o) if order == "PSO" else (p, o, s) for s, o in pairs]
            for triple in sorted(triples):
                b.extend(pack("<3Q", *triple))
        streams[order] = bytes(b)
    return streams


def expected(graph, path):
    return dict(
        predicates=len(graph),
        rows=sum(map(len, graph.values())),
        bytes=path.stat().st_size,
        image=audit.sha(path),
        **{k: hashlib.sha256(v).hexdigest() for k, v in independent(graph).items()},
    )


def literal_graph(path):
    def column(v):
        if not v:
            return bytes(24)
        base = min(v)
        width = (max(v) - base).bit_length()
        buf = bytearray(pack("<3Q", len(v), base, width))
        word = bits = 0
        for x in v:
            word |= (x - base) << bits
            bits += width
            if bits >= 64:
                buf.extend(pack("<Q", word & MASK))
                word >>= 64
                bits -= 64
        if bits:
            buf.extend(pack("<Q", word))
        return bytes(buf)

    def unit(n, start):
        return pack("<3Q", n, start, 65 if n > 1 else 0)

    # Includes an implicit monotone inverse, degenerate cold alphabets, a
    # non-power-of-two alphabet, duplicate subjects and wide rank counters.
    graph = {
        0: [(0, 1), (1, 2), (2, 3), (3, 4)],
        1: [(MASK, 0), (MASK, 1), (MASK, 2), (MASK, MASK)],
        2: [(s, 7) for s in range(65)],  # wire == fwd + inv
        3: [(s, 9) for s in range(257)],  # omitted inverse, packet loses
        11: sorted((i // 13, MASK - (i % 13)) for i in range(1025)),
        MASK - 1: sorted((i * 37, (i * 2999) % 604) for i in range(65_537)),
        MASK: [(0, 0), (MASK, MASK)],
    }
    at = 0
    with path.open("xb") as out:
        directory = []
        for p, pairs in sorted(graph.items()):
            n = len(pairs)
            objects = sorted(set(o for _, o in pairs))
            g = len(objects)
            labels = {o: j for j, o in enumerate(objects)}
            f = [labels[o] for _, o in pairs]
            pos = sorted(range(n), key=f.__getitem__)
            ends = [0] * g
            for i, k in enumerate(pos):
                ends[f[k]] = i + 1
            columns = [
                column([s for s, _ in pairs]),
                column(f),
                column(ends),
                column([] if pos == list(range(n)) else pos),
                column(objects),
                unit(g, 0),
                unit(g, 1),
                bytes(24),
            ]
            raw = pack("<8s6Q", ledger.MAGIC, 1, n, p, n, g, 3) + b"".join(columns)
            out.write(raw)
            directory.append(pack("<4Q", p, n, at, len(raw)))
            at += len(raw)
        out.write(b"".join(directory))
        out.write(
            pack("<8s3Q", ledger.STOCK, len(graph), sum(map(len, graph.values())), at)
        )
    return graph


def refused(call):
    try:
        call()
    except (AssertionError, ValueError):
        return
    raise AssertionError("a malformed case was accepted")


def checks(build, out):
    out.mkdir()
    source = out / "synthetic.seg"
    graph = literal_graph(source)
    pin = expected(graph, source)
    # Frozen cross-build comparison using the original measured encoder on
    # this generated fixture, in addition to the independent sorted tuples.
    assert (
        pin["image"]
        == "2789bcb5ac0f133a9111ffb7b143028d2b78a513584755b50620fa39e9d8470c"
    )
    pinned = {
        "frames.tsv": "4dc4ab881af835c248119761e96fc7046980c75fa5a73e417a4585cde4f72206",
        "packets.tsv": "f430e7911cc419668d3add71823efa9a4131e2f91210e0ae0433cf82cb7ed127",
        "storage.json": "2f8b979670200bada5b1ab97f054740bab10ffd1f91eda66f32cccccac2f6f76",
        "image.held": "e34a0bd8563e512932a4b65c23010566f5b200ffe3a8128d76b360df0d4f6b86",
        "streams.tsv": "35660f14e6e1dedbb964049e64f2496d7a596b6956b3fecc014b2f3df79cb729",
        "orders.json": "fec775c6c4c246e1d84193d04b2da5f6af1b23f639f08299c41883648376251e",
    }
    main = out / "adaptive"
    run.trial(build, source, main, pin, pins=pinned)
    rows = ledger.parse(main / "frames.tsv", run.MAX, run.LIMIT)
    assert [r["decision"] for r in rows] == [
        "adopt",
        "adopt",
        "tie",
        "loss",
        "adopt",
        "adopt",
        "adopt",
    ]
    for name, opts, decision, count in [
        ("copy", {"max_rows": 0}, "row_cap_frames", 7),
        ("mixed", {"max_rows": 1024}, "row_cap_frames", 2),
        ("workspace", {"mib": 161}, "workspace_frames", 1),
    ]:
        run.trial(build, source, out / name, pin, **opts)
        assert audit.load(out / name / "storage.json")["all"][decision] == count
    exe = build / "census"
    for order, want in independent(graph).items():
        for folder in ("adaptive", "copy", "mixed", "workspace"):
            actual = subprocess.check_output(
                [exe, "emit", out / folder / "image.held", order, "192"]
            )
            assert actual == want, (folder, order)

    def reject(*args):
        with (out / "refusals.log").open("ab") as err:
            proc = subprocess.run([exe, *args], stdout=subprocess.DEVNULL, stderr=err)
        assert proc.returncode != 0

    held = main / "image.held"
    short = out / "short.seg"
    short.write_bytes(source.read_bytes()[:-1])
    reject("encode", short, out / "short.held", "100000", "192")
    reject("encode", source, held, "100000", "192")
    assert audit.sha(held) == pinned["image.held"]
    reject("encode", source, out / "over.held", "300000001", "192")
    reject("encode", source, out / "mem.held", "100000", "7169")
    reject("emit", source, "both", "192")
    reject("emit", held, "OPS", "192")
    image = held.read_bytes()

    def corrupt(name, offset):
        raw = bytearray(image)
        raw[offset] ^= 1
        path = out / (name + ".held")
        path.write_bytes(raw)
        reject("emit", path, "both", "192")

    corrupt("tag", 48)
    mark = image.index(b"TLSLSD02")
    corrupt("wide-cut", mark + 16 + rows[5]["root"])
    offset = sum(r["output"] for r in rows[:4])
    mark = image.index(b"TLSLSD01", offset)
    corrupt("narrow-cut", mark + 16 + rows[4]["root"])
    corrupt("event", mark + rows[4]["wire"] - 1)
    refused(lambda: ledger.verify_entry({**rows[0], "wire": 0}, run.MAX, run.LIMIT))
    refused(
        lambda: ledger.verify_entry(
            {**rows[2], "decision": "adopt"}, run.MAX, run.LIMIT
        )
    )
    framed = subprocess.check_output([exe, "emit", held, "both", "192"])
    bad_digest = bytearray(framed)
    bad_digest[-1] ^= 1
    for name, raw in [("empty", b""), ("tail", framed + b"x"), ("body", bad_digest)]:
        folder = out / name
        folder.mkdir()
        refused(lambda: run.collect(io.BytesIO(raw), folder, rows, pin))
    refused(lambda: run.trial(build, source, out / "wrong", dict(pin, image="0" * 64)))
    assert not (out / "wrong/image.held").exists()
    print(
        "Synthetic cross-build, both tuple orders, byte and workspace gates, corruption and refusal cases passed."
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: test.py BUILD NEW_TESTS")
    checks(*(Path(a).resolve() for a in sys.argv[1:]))
