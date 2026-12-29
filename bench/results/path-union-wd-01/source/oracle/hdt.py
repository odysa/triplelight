"""Read-only layout for one externally authenticated four-section SPO HDT."""

from dataclasses import dataclass
import os


def need(ok, code):
    if not ok:
        raise ValueError(code)


def get(fd, pos, n):
    data = os.pread(fd, n, pos)
    need(len(data) == n, "truncated section")
    return data


def crc(data, bits):
    check = 0
    for b in data:
        check ^= b
        for _ in range(8):
            if bits == 8:
                check = ((check << 1) & 255) ^ (7 if check & 128 else 0)
            else:
                check = (check >> 1) ^ (0xA001 if check & 1 else 0)
    return check


def vbyte(data, pos):
    x = 0
    for shift in range(0, 64, 7):
        need(pos < len(data), "truncated vbyte")
        v = data[pos]
        pos += 1
        x |= (v & 127) << shift
        if v & 128:
            need(x < 1 << 63, "vbyte overflow")
            return x, pos
    raise ValueError("unterminated vbyte")


@dataclass(frozen=True)
class Tape:
    fd: int
    start: int
    n: int
    bits: int

    def number(self, i):
        need(0 <= i < self.n, "offset out of range")
        a, b = divmod(i * self.bits, 8)
        raw = get(self.fd, self.start + a, (self.bits + b + 7) // 8)
        return (int.from_bytes(raw, "little") >> b) & ((1 << self.bits) - 1)


@dataclass(frozen=True)
class Words:
    count: int
    block: int
    offsets: Tape
    start: int
    length: int

    def read_block(self, block):
        a, b = self.offsets.number(block), self.offsets.number(block + 1)
        need(0 <= a < b <= self.length and b - a <= 16 << 20, "dictionary block extent")
        raw = get(self.offsets.fd, self.start + a, b - a)
        values = []
        i = 0
        for j in range(min(self.block, self.count - block * self.block)):
            prefix = 0
            if j:
                prefix, i = vbyte(raw, i)
                need(prefix <= len(values[-1]), "front-code length")
            end = raw.index(0, i)
            value = (values[-1][:prefix] if prefix else b"") + raw[i:end]
            need(value and len(value) <= 1 << 20, "dictionary term length")
            values.append(value)
            i = end + 1
        need(i == len(raw), "dictionary trailing data")
        return values

    def lookup(self, ids):
        active = -1
        for index in ids:
            need(1 <= index <= self.count, "ID outside section")
            block, slot = divmod(index - 1, self.block)
            if block != active:
                terms = self.read_block(block)
                active = block
            yield terms[slot]


class Reader:
    def __init__(self, fd):
        self.fd = fd
        self.size = os.fstat(fd).st_size
        self.pos = 0

    def step(self, n):
        start = self.pos
        self.pos += n
        need(0 <= start <= self.pos <= self.size, "section extent")
        return start

    def control(self, kind, name):
        data = os.pread(self.fd, 65536, self.pos)
        need(data.startswith(b"$HDT" + bytes([kind])), "control tag")
        a = data.index(0, 5)
        b = data.index(0, a + 1)
        need(data[5:a] == name, "control format")
        need(crc(data[: b + 1], 16).to_bytes(2, "little") == data[b + 1 : b + 3], "control checksum")
        self.step(b + 3)
        props = {}
        for pair in data[a + 1 : b].split(b";"):
            if pair:
                key, value = pair.split(b"=", 1)
                need(key not in props, "duplicate property")
                props[key] = value
        return props

    def header(self, kind, width, items):
        data = os.pread(self.fd, 64, self.pos)
        need(data[0] == kind, "section tag")
        i = 1 + int(width)
        fields = []
        for _ in range(items):
            x, i = vbyte(data, i)
            fields.append(x)
        need(crc(data[:i], 8) == data[i], "header checksum")
        self.step(i + 1)
        return data[1] if width else 1, fields

    def tape(self, bitmap=False):
        bits, (n,) = self.header(1, not bitmap, 1)
        need(0 < bits <= 64 and n > 0, "unsupported packed width")
        # Payload authentication is via the full pinned HDT SHA-256.
        start = self.step((bits * n + 7) // 8 + 4)
        return Tape(self.fd, start, n, bits)

    def words(self):
        _, (count, length, block) = self.header(2, False, 3)
        offsets = self.tape()
        need(
            count > 0 and 0 < block <= 65536 and offsets.n == (count + block - 1) // block + 1,
            "PFC offsets",
        )
        need(offsets.number(0) == 0 and offsets.number(offsets.n - 1) == length, "PFC sentinel")
        return Words(count, block, offsets, self.step(length + 4), length)

    def layout(self):
        fmt = b"<http://purl.org/HDT/hdt#"
        self.control(1, fmt + b"HDTv1>")
        self.step(int(self.control(2, b"ntriples")[b"length"]))
        self.control(3, fmt + b"dictionaryFour>")
        words = [self.words() for _ in range(4)]
        need(self.control(4, fmt + b"triplesBitmap>").get(b"order") == b"1", "SPO required")
        y, z, p, o = self.tape(True), self.tape(True), self.tape(), self.tape()
        need(self.pos == self.size and max(p.bits, o.bits) <= 32, "trailing bytes or wide codes")
        for bitmap, values in ((y, p), (z, o)):
            need(values.n <= bitmap.n <= ((values.n + 63) // 64) * 64, "bitmap extent")
        return words, (y, z, p, o)
