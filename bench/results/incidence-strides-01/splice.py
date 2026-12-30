"""Independent transformation from the frozen image, with no SEG decoder."""

from hashlib import sha256
import struct
from study import directory

BLOCK = 1 << 20


def blocks(read, n):
    while n:
        count = min(n, BLOCK)
        yield read(count)
        n -= count


def thin(data, width, count, step):
    """Keep boundary step,2*step,..., with width bits per whole boundary."""
    out = bytearray()
    carry = bits = 0
    mask = (1 << width) - 1
    for k in range(step, count + 1, step):
        offset = (k - 1) * width
        start, skip = divmod(offset, 8)
        row = (
            int.from_bytes(data[start : (offset + width + 7) // 8], "little") >> skip
        ) & mask
        carry |= row << bits
        bits += width
        n = bits // 8
        out.extend((carry & ((1 << (n * 8)) - 1)).to_bytes(n, "little"))
        carry >>= n * 8
        bits -= n * 8
    if bits:
        out.append(carry)
    out.extend(bytes((-len(out)) % 8))
    return out


def projected(read, p, t, new):
    stride = new["R"] // t["R"]
    q = 1 + ((p["n"] - 1) >> t["b"])
    count = (p["g"] - 1) // t["R"]
    yield read(80)
    assert read(8) == struct.pack("<Q", t["R"])
    yield struct.pack("<Q", new["R"])
    yield from blocks(read, 192 + p["axes"] + t["hist_bytes"] - 88)
    for name, width in (("walk", 64), ("samples", (p["b"] + 1) * q)):
        raw = read(t[name])
        field = thin(raw, width, count, stride)
        assert len(field) == new[name]
        yield field
        del raw, field
    yield from blocks(read, t["main"])
    assert t["tail"] == 0


def compose(s, pair):
    """Hash an actual stream of the substituted bytes and recomputed directory."""
    original, full, selected = sha256(), sha256(), sha256()
    changed = []
    with s.old.open("rb") as a, pair.open("rb") as b:

        def read(n):
            raw = a.read(n)
            assert len(raw) == n, "short baseline"
            original.update(raw)
            return raw

        def compare(data):
            got = b.read(len(data))
            assert got == data, "native output differs from independent thinning"
            selected.update(got)

        size = 0
        for i, t in enumerate(s.pa):
            start = a.tell()
            if i in s.targets:
                prior = b.tell()
                digest = sha256()
                for data in projected(read, s.a[i], t, s.pb[i]):
                    compare(data)
                    full.update(data)
                    digest.update(data)
                    size += len(data)
                assert b.tell() - prior == s.pb[i]["actual"]
                changed.append(
                    dict(
                        frame=i,
                        source_offset=start,
                        subfile_offset=prior,
                        virtual_offset=size - s.pb[i]["actual"],
                        bytes=s.pb[i]["actual"],
                        sha256=digest.hexdigest(),
                    )
                )
            else:
                for data in blocks(read, t["actual"]):
                    full.update(data)
                    size += len(data)
            assert a.tell() - start == t["actual"]
        assert read(s.directory_bytes) == directory(s.pa)
        assert not a.read(1) and a.tell() == s.before
        assert original.hexdigest() == s.old_sha, "wrong baseline digest"
        compare(directory(s.audit))
        assert not b.read(1) and b.tell() == s.pair
        leaf = directory(s.pb)
        size += len(leaf)
        full.update(leaf)
        assert size == s.after
        return dict(
            replaced=changed,
            old_sha256=original.hexdigest(),
            selected_sha256=selected.hexdigest(),
            virtual_sha256=full.hexdigest(),
            virtual_bytes=size,
            materialized_full=False,
            directory_sha256=sha256(leaf).hexdigest(),
            directory_bytes=len(leaf),
        )


def tiny_subset(s, complete, pair):
    """Extract native tiny outputs for the no-build test, never a full graph."""
    assert s.tiny and complete.stat().st_size == s.after < 100000
    with complete.open("rb") as src, pair.open("xb") as dst:
        for i, t in enumerate(s.pb):
            frame = src.read(t["actual"])
            if i in s.targets:
                dst.write(frame)
        assert src.read() == directory(s.pb)
        dst.write(directory(s.audit))
