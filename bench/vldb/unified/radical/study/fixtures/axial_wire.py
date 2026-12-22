"""Independent TLAR0001 decoder, accounting and strict SPO comparison."""
import struct

ROW = struct.Struct("<QQQ")
WIDTH = (19, 7, 20)
BYTES = (3, 1, 3)
MASK = tuple((1 << k) - 1 for k in WIDTH)


def require(condition, failure):
    if not condition:
        raise ValueError(failure)


def page(data, count, bases, rows, roles):
    mode = data[0]
    require(mode <= 3, "page type")
    i, start, first, final = 1, len(rows), 1 << 48, -1
    while i < len(data):
        require(i + 6 <= len(data), "short header")
        code = int.from_bytes(data[i:i + 6], "little")
        i += 6
        axis = (code >> 46) - 1
        roles[axis + 1] += 1
        require(mode >= 2 or axis < mode, "incompatible type")
        key = code & ((1 << 46) - 1)
        s, p, o = key & MASK[0], key >> 39, (key >> 19) & MASK[2]
        rows.append((bases[0] + s, bases[1] + p, bases[2] + o))
        first = min(first, key)
        final = max(final, key)
        if axis < 0:
            continue
        low = [s, p, o]
        d, bits = BYTES[axis], WIDTH[axis]
        limit = (1 << (d * 8 - bits)) - 1
        more = True
        while more:
            code = int.from_bytes(data[i:i + d], "little") >> bits
            more = code == limit
            n = limit if more else code + 1
            for field in range(n):
                require(i + d <= len(data), "short field")
                val = int.from_bytes(data[i:i + d], "little")
                i += d
                if not field:
                    val &= MASK[axis]
                require(low[axis] < val <= MASK[axis], "invalid extension")
                low[axis] = val
                final = max(final, (low[1] << 39) | (low[2] << 19) | low[0])
                rows.append(tuple(x + z for x, z in zip(bases, low)))
    require(len(rows) - start == count, "page cardinality")
    return first, final, mode


def tiles(data, dims):
    s, p, o = dims
    if s and not p and not o:
        length = s * 24
        keys = list(ROW.iter_unpack(data[:length]))
        require(all(a < b for a, b in zip(keys, keys[1:])), "sparse keys")
        return keys, length, 1
    n = sum(dims)
    groups = struct.unpack_from(f"<{n}Q", data)
    s_pos = groups[:s]
    p_pos = groups[s:s+p]
    o_pos = groups[s+p:]
    keys = ((a, b, c) for b in p_pos for c in o_pos for a in s_pos)
    for values in (s_pos, p_pos, o_pos):
        require(all(a < b for a, b in zip(values, values[1:])), "dense keys")
    return keys, n * 8, 0


def verify(image, source):
    data = memoryview(image)
    tag, n, s, p, o, body_bytes = struct.unpack_from("<8s5Q", data)
    require(tag == b"TLAR0001" and n * 24 == source.stat().st_size, "identity")
    keys, bases, sparse = tiles(data[48:], (s, p, o))
    t = s if sparse else s * p * o
    sizes = struct.unpack_from(f"<{t}Q", data, 48 + bases)
    offsets = struct.unpack_from(f"<{t + 1}Q", data, 48 + bases + 8*t)
    body = data[56 + bases + 16*t:]
    require(sum(sizes) == n and len(body) == body_bytes == offsets[-1], "totals")
    require(offsets[0] == 0, "origin")
    rows, modes, roles = [], [0]*4, [0]*4
    total, fences = 0, 0
    for index, (base, size) in enumerate(zip(keys, sizes, strict=True)):
        require(all(not x & y for x, y in zip(base, MASK)), "alignment")
        raw = body[offsets[index]:offsets[index+1]]
        parts = (size + 255) // 256
        total += parts
        start = 14*parts if parts > 1 else 0
        fences += start
        last = -1
        for j in range(parts):
            end = struct.unpack_from("<Q", raw, 14*j)[0] if parts > 1 else len(raw)
            require(start < end <= len(raw), "page end")
            first, final, mode = page(raw[start:end], min(256, size-256*j), base, rows, roles)
            modes[mode] += 1
            require(last < first, "page order")
            if parts > 1:
                declared = int.from_bytes(raw[14*j+8:14*j+14], "little")
                require(declared == final, "wrong fence")
            start, last = end, final
        require(start == len(raw), "tile length")
    rows.sort()
    for got, expected in zip(rows, ROW.iter_unpack(source.read_bytes()), strict=True):
        require(got == expected, "SPO mismatch")
    return dict(
        geometry=dict(rows=n, tiles=t, pages=total, fences=fences, sparse=sparse,
                      bases=bases, body=body_bytes),
        size=dict(payload=bases+body_bytes-total-fences, navigation=8*(2*t+1)+8*(fences//14),
                  replicas=6*(fences//14), framing=48+total),
        modes=modes, roles=roles, saving=6*n+total+fences-body_bytes,
    )
