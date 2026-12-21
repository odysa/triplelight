"""Post-hoc control with constant blocks, zero masks and promised-prefix fallback."""

from struct import Struct

from .directory_shifts import HEADER, PAGE, WIDTH, Plan, Stream, digits, promised_fields, take


INDEX = Struct("<IIQQ")


def control(c, b, t):
    mode = "group" if c == (1 << b) + 1 else "base"
    return Plan(c, b, t, 0, mode, True)


def zero_bits(plan):
    return WIDTH + ((plan.c - 1) ** (WIDTH - plan.t) - 1).bit_length()


def build(plan, words):
    if not words or len(words) % PAGE:
        raise ValueError("require complete pages")
    index, directory, payload = bytearray(), Stream(), Stream()
    counts = [0, 0, 0]
    for start in range(0, len(words), PAGE):
        d, z = directory.bits, payload.bits
        same = hot = 0
        for j, word in enumerate(words[start:start + PAGE]):
            if len(word) != WIDTH or min(word) < 0 or max(word) >= plan.c:
                raise ValueError("invalid word")
            if word.count(word[0]) == WIDTH:
                same |= 1 << j
                directory.put(word[0], plan.alphabet_bits)
                counts[0] += 1
            elif word.count(0) >= plan.t:
                hot |= 1 << j
                flags = sum(1 << pos for pos, x in enumerate(word) if x)
                rest = digits([x - 1 for x in word if x], plan.c - 1)
                payload.put(flags | rest << WIDTH, zero_bits(plan))
                counts[1] += 1
            else:
                upper, lower = promised_fields(plan, word)
                directory.put(upper, plan.fixed_dir_bits)
                payload.put(lower, plan.payload_bits)
                counts[2] += 1
        index.extend(INDEX.pack(d, z, same, hot))
    header = HEADER.pack(b"DRS1", plan.c - 1, plan.b, plan.t, 0, len(words), len(directory.data))
    return b"".join((header, index, directory.data, payload.data)), counts


class Reader:
    def __init__(self, image):
        magic, c, b, t, k, self.blocks, size = HEADER.unpack_from(image)
        if magic != b"DRS1" or k or not self.blocks or self.blocks % PAGE:
            raise ValueError("unexpected format")
        self.data = image
        self.plan = p = control(c + 1, b, t)
        self.directory = HEADER.size + self.blocks // PAGE * INDEX.size
        self.payload = self.directory + size
        self.d, self.w, self.z = p.fixed_dir_bits, p.payload_bits, zero_bits(p)
        self.a = p.alphabet_bits

    def sizes(self):
        return HEADER.size, self.directory - HEADER.size, self.payload - self.directory, len(self.data) - self.payload

    def answer(self, i, j):
        if not (0 <= i < self.blocks and 0 <= j < WIDTH):
            raise IndexError("column out of range")
        page, pos = divmod(i, PAGE)
        d, z, same, hot = INDEX.unpack_from(self.data, HEADER.size + page * INDEX.size)
        bit = 1 << pos
        before = bit - 1
        nc, nz = (same & before).bit_count(), (hot & before).bit_count()
        nf = pos - nc - nz
        upper = 8 * self.directory + d + nc * self.a + nf * self.d
        lower = 8 * self.payload + z + nz * self.z + nf * self.w
        p = self.plan
        if same & bit:
            return take(self.data, upper, self.a), True
        if hot & bit:
            if not take(self.data, lower + j, 1):
                return 0, True
            rank = take(self.data, lower, j).bit_count()
            tail = take(self.data, lower + WIDTH, self.z - WIDTH)
            return 1 + tail // (p.c - 1) ** rank % (p.c - 1), False
        if j >= p.t:
            tail = take(self.data, lower + p.t * p.b, self.w - p.t * p.b)
            return tail // p.c ** (j - p.t) % p.c, False
        high = take(self.data, upper, self.d)
        tag = take(self.data, lower + p.b * j, p.b)
        if p.kind == "group":
            absent = high // p.c ** (j >> p.b) % p.c
            return (absent + 1 + tag) % p.c, True
        return ((high // p.high ** j % p.high) << p.b) | tag, True


SPARSE = Struct("<IQ")


def sparse(plan, words):
    """A bitmap and an explicit nonzero offset per block, one low field per present rank."""
    if not words or len(words) % PAGE:
        raise ValueError("require complete pages")
    index, upper, lower = bytearray(), Stream(), Stream()
    nhigh = ((plan.c - 2) >> plan.b).bit_length()
    count = 0
    for word in words:
        if len(word) != WIDTH or min(word) < 0 or max(word) >= plan.c:
            raise ValueError("invalid word")
        flags = sum(1 << j for j, x in enumerate(word) if x)
        index.extend(SPARSE.pack(count, flags))
        for x in word:
            if x:
                count += 1
                upper.put((x - 1) >> plan.b, nhigh)
                lower.put((x - 1) % (1 << plan.b), plan.b)
    header = HEADER.pack(b"DRB1", plan.c - 1, plan.b, plan.t, 0, len(words), count)
    return b"".join((header, index, upper.data, lower.data))


class SparseReader:
    def __init__(self, image):
        magic, c, b, t, k, self.blocks, self.count = HEADER.unpack_from(image)
        if magic != b"DRB1" or k or not self.blocks or self.blocks % PAGE:
            raise ValueError("unexpected bitmap header")
        self.data = image
        self.plan = control(c + 1, b, t)
        self.h = ((c - 1) >> b).bit_length()
        self.upper = HEADER.size + self.blocks * SPARSE.size
        self.lower = self.upper + (self.count * self.h + 7) // 8
        if self.lower + (self.count * b + 7) // 8 != len(image):
            raise ValueError("wrong bitmap size")

    def sizes(self):
        return HEADER.size, self.upper - HEADER.size, self.lower - self.upper, len(self.data) - self.lower

    def answer(self, i, j):
        if not (0 <= i < self.blocks and 0 <= j < WIDTH):
            raise IndexError("column out of range")
        start, mask = SPARSE.unpack_from(self.data, HEADER.size + i * SPARSE.size)
        if not mask & (1 << j):
            return 0
        rank = start + (mask & ((1 << j) - 1)).bit_count()
        high = take(self.data, 8 * self.upper + rank * self.h, self.h)
        low = take(self.data, 8 * self.lower + rank * self.plan.b, self.plan.b)
        return 1 + (high << self.plan.b) + low
