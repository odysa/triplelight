"""Offline mutations, synthetic frames and order checks. No graph or compiler."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import struct
from types import SimpleNamespace

from pins import E, read, digest
from study import LIMIT, Study, directory
import acquire
import splice


def reject(op):
    try:
        op()
    except (AssertionError, ValueError):
        return
    raise AssertionError("damaged observation passed")


def pack(values, width):
    # Independent little-endian bit writer, including final word padding.
    buf = bytearray()
    pos = 0
    for x in values:
        for bit in range(width):
            if pos % 8 == 0:
                buf.append(0)
            buf[-1] |= ((x >> bit) & 1) << (pos % 8)
            pos += 1
    buf.extend(bytes((-len(buf)) % 8))
    return bytes(buf)


class Bytes:
    def __init__(self, data):
        self.data = data

    def open(self, mode):
        assert mode == "rb"
        return BytesIO(self.data)

    def stat(self):
        return SimpleNamespace(st_size=len(self.data))


def composition():
    # Synthetic bytes isolate projection and cumulative directory offsets.
    n, g = 1027, 281
    before, after = 64, 128
    p = dict(n=n, g=g, b=9, axes=72)
    walk = [10, 20, 30, 40]
    samples = list(range(12))
    hist = bytes(8)
    body = bytes(1160)

    def fake(r, cuts, counts):
        offsets = pack(cuts, 64)
        starts = pack(counts, 10)
        block = (
            bytes(80)
            + struct.pack("<Q", r)
            + bytes(176)
            + hist
            + offsets
            + starts
            + body
        )
        t = dict(
            p=9,
            b=9,
            n=n,
            R=r,
            walk=len(offsets),
            samples=len(starts),
            hist_bytes=len(hist),
            main=len(body),
            tail=0,
            actual=len(block),
        )
        return t, block

    t, a = fake(before, walk, samples)
    u, b = fake(after, walk[1::2], samples[3:6] + samples[9:12])
    one = b + directory([u])
    extra = dict(p=1, n=2, actual=24)
    prefix = bytes(24)
    old = prefix + a + directory([extra, t])
    full = prefix + b + directory([extra, u])
    s = SimpleNamespace(
        a=[None, p],
        targets={1},
        pa=[extra, t],
        pb=[extra, u],
        audit=[u],
        old=Bytes(old),
        old_sha=digest(old),
        directory_bytes=96,
        before=len(old),
        after=len(full),
        pair=len(one),
    )
    proof = splice.compose(s, Bytes(one))
    assert proof["virtual_sha256"] == digest(full)
    h = sha256()
    eq = acquire.equivalent(Bytes(one), Bytes(one), proof["replaced"][0], u, h)
    assert eq["one"] == digest(one) and eq["body"] == digest(b) == h.hexdigest()
    for at in (80, 288, len(b) - 1, len(one) - 32):
        damaged = bytearray(one)
        damaged[at] ^= 1
        reject(lambda: splice.compose(s, Bytes(damaged)))
    reject(lambda: splice.compose(s, Bytes(one + b"\0")))
    for width, stride in ((19 * 514, 4), (19 * 963, 8), (63, 2)):
        items = [(((1 << width) - 1) // 31) * (1 + i) for i in range(18)]
        assert splice.thin(pack(items, width), width, len(items), stride) == pack(
            items[stride - 1 :: stride], width
        )


def frames():
    header = lambda role: struct.pack("<3Q", 19, 1, role)
    pos = struct.pack("<3Q", 19, 6, 5)
    pso = struct.pack("<3Q", 19, 5, 6)
    data = header(1) + pos + header(0) + pso

    def check(data):
        hashes = {"POS": sha256(), "PSO": sha256()}
        pipe = BytesIO(data)
        got = {}
        acquire.consume(
            pipe,
            [(dict(p=19, n=1), 4)],
            hashes,
            lambda i, k, r: got.update({(i, k): r}),
        )
        assert not pipe.read(1)
        for name, body in (("POS", pos), ("PSO", pso)):
            assert hashes[name].hexdigest() == digest(body) == got[4, name]["digest"]

    check(data)
    for bad in (
        data[:1],
        data[:-1],
        data + b"\0",
        header(0) + data[24:],
        header(1) + pso + header(0) + pos,
    ):
        reject(lambda: check(bad))


def negative():
    import audit

    composition()
    frames()
    r = read(E / "records.json")
    proto = read(E / "registration.json")["protocol"]
    s = Study(True)
    req = proto["studies"]["tiny"]
    v = r["tiny/composition.json"]
    reject(lambda: audit.proof_check(s, dict(v, materialized_full=True), req))
    damaged = deepcopy(v)
    damaged["replaced"][1]["virtual_offset"] += 8
    reject(lambda: audit.proof_check(s, damaged, req))
    r["tiny/2/POS.json"]["digest"] = r["tiny/2/PSO.json"]["digest"]
    reject(lambda: audit.ordered(s, "tiny", r))
    stages = [r[name + ".usage.json"] for name in proto["stages"]]
    tail = r["memory.json"]["tail"]
    stages[0]["direct"] = LIMIT - tail["parent"]
    reject(lambda: audit.gate(stages, tail))
    failed = read(E / "failed.json")
    failed["status"] = "passed"
    reject(lambda: audit.check_prior(failed, proto))
