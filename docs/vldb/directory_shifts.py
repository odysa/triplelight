"""A bit-level reverse-list experiment over 64 ranked columns at a time.

Separate from the RDF readers. The file stores ranked answers for one predicate.
The test compares a public shift table with dynamically promoted prefixes and
a fixed promised prefix. Both versions have a working decoder from bytes alone.
"""

from dataclasses import dataclass
from random import Random
from struct import Struct


WIDTH = 64
PAGE = 64
HEADER = Struct("<4sBBBHII")
PATCH = Struct("<IQ")
LOW = (1 << WIDTH) - 1
MAGIC = {"base": b"DRL", "group": b"DRG", "rotate": b"DRR"}


def packed_size(bits):
    return (bits + 7) // 8


def take(data, bit, width):
    start, head = divmod(bit, 8)
    return (int.from_bytes(data[start:start + packed_size(head + width)], "little") >> head) % (1 << width)


def digits(xs, radix):
    value = 0
    for x in reversed(xs):
        value = value * radix + x
    return value


class Stream:
    """Append fields without losing the partial byte of an earlier field."""

    def __init__(self):
        self.data = bytearray()
        self.bits = 0

    def put(self, value, width):
        if value < 0 or value.bit_length() > width:
            raise ValueError("field does not fit")
        head = self.bits % 8
        code = (value << head).to_bytes(packed_size(head + width), "little")
        if head:
            self.data[-1] |= code[0]
            code = code[1:]
        self.data.extend(code)
        self.bits += width


@dataclass(frozen=True)
class Plan:
    c: int
    b: int
    t: int
    k: int
    kind: str = "base"
    packed: bool = False

    def __post_init__(self):
        if not (1 <= self.b <= 7 and 1 << self.b < self.c <= 256 and 1 <= self.t < WIDTH
                and self.k in (0, 1, 4, 16, 64, 256)):
            raise ValueError("unsupported alphabet, probe width, target or center count")
        if self.kind not in MAGIC or (self.k and self.kind != "base"):
            raise ValueError("unknown combination of layout and public centers")
        if self.kind == "group" and self.c != (1 << self.b) + 1:
            raise ValueError("missing-symbol groups need C = B + 1 and no centers")

    @property
    def high(self):
        return ((self.c - 1) >> self.b) + 1

    @property
    def alphabet_bits(self):
        return (self.c - 1).bit_length()

    @property
    def selector_bits(self):
        return (self.k - 1).bit_length() if self.k else 0

    @property
    def centers_bytes(self):
        return self.k * (WIDTH // 8) * self.alphabet_bits

    def align(self, bits):
        return bits if self.packed else 8 * packed_size(bits)

    def promoted_bits(self, p):
        return self.align((self.high ** p - 1).bit_length())

    @property
    def length_bits(self):
        return (self.t - 1).bit_length() if self.packed else 8

    @property
    def prefix(self):
        if self.kind != "rotate":
            return self.t
        L = self.c - (1 << self.b) + 1
        limit = (self.c * (WIDTH - self.t + 1) - 1) // L
        return max(0, WIDTH - limit)

    @property
    def fixed_dir_bits(self):
        if self.kind == "rotate":
            return self.align((self.c * self.high ** self.prefix - 1).bit_length())
        if self.kind == "group":
            groups = 1 + ((self.t - 1) >> self.b)
            return self.align((self.c ** groups - 1).bit_length())
        return self.promoted_bits(self.t)

    @property
    def payload_bits(self):
        q = WIDTH - self.t
        if self.k == 0 and self.kind != "rotate":
            return self.align(self.b * self.t + (self.c ** q - 1).bit_length())
        residual = self.c - (1 << self.b) + 1
        return self.align(self.b * WIDTH + (residual ** q - 1).bit_length())


def public_centers(plan):
    """Fixed independently of the graph. Include constant offsets first."""
    rng = Random(86221 + 257 * plan.c + plan.b)
    for i in range(plan.k):
        if i < plan.c:
            yield bytes([i]) * WIDTH
        else:
            yield bytes(rng.randrange(plan.c) for _ in range(WIDTH))


def membership(c, miss, center):
    """A 64-bit column mask for each symbol. This table is construction scratch."""
    masks = [0] * c
    for j, a in enumerate(center):
        for delta in range(miss):
            masks[(a + delta) % c] |= 1 << j
    return masks


def select(plan, word, masks):
    """Minimize the promoted prefix. Break equal-cost ties by public center order."""
    occurrences = {}
    for j, x in enumerate(word):
        occurrences[x] = occurrences.get(x, 0) | (1 << j)
    best, chosen = WIDTH + 1, None
    q = WIDTH - plan.t
    for k, mask in enumerate(masks):
        misses = LOW
        for x, columns in occurrences.items():
            misses ^= columns & mask[x]
        if misses.bit_count() <= q:
            return k, 0, k + 1
        if (misses >> (best - 1)).bit_count() > q:
            continue
        a, z = 1, min(plan.t, best - 1)
        while a < z:
            mid = (a + z) // 2
            if (misses >> mid).bit_count() <= q:
                z = mid
            else:
                a = mid + 1
        best, chosen = a, k
    return chosen, best, plan.k


def rotation(plan, word):
    """Use a sliding cyclic window over frequencies to find a feasible constant shift."""
    freq = [0] * plan.c
    for x in word[plan.prefix:]:
        freq[x] += 1
    size = (1 << plan.b) - 1
    hits = sum(freq[:size])
    goal = plan.t - plan.prefix
    for a in range(plan.c):
        if hits >= goal:
            return a
        hits += freq[(a + size) % plan.c] - freq[a]
    raise ArithmeticError("constant shift bound failed")


def _shifted_payload(plan, word, p, center):
    maximum = (1 << plan.b) - 1
    L = plan.c - maximum
    tags = 0
    residuals = []
    for j, x in enumerate(word):
        if j < p:
            tag = x & maximum
        else:
            delta = (x - center[j]) % plan.c
            tag = min(delta, maximum)
            if tag == maximum:
                residuals.append(delta - maximum)
        tags |= tag << (plan.b * j)
    if len(residuals) > WIDTH - plan.t:
        raise ArithmeticError("too many misses")
    return tags | digits(residuals, L) << (WIDTH * plan.b)


def promised_fields(plan, word):
    field = 1 << plan.b
    xs = word[:plan.t]
    if plan.kind == "group":
        missing, suffixes = [], []
        for start in range(0, plan.t, field):
            block = xs[start:start + field]
            absent = next(v for v in range(plan.c) if v not in block)
            missing.append(absent)
            suffixes.extend((x - absent - 1) % plan.c for x in block)
        high, tags = digits(missing, plan.c), digits(suffixes, field)
    else:
        high = digits([x >> plan.b for x in xs], plan.high)
        tags = digits([x % field for x in xs], field)
    return high, tags | digits(word[plan.t:], plan.c) << (plan.b * plan.t)


def build(plan, words):
    """Serialize all sections including offsets and the public table. Return work too."""
    if not words or len(words) % PAGE:
        raise ValueError("require a positive whole number of pages")
    centers = list(public_centers(plan))
    masks = [membership(plan.c, (1 << plan.b) - 1, a) for a in centers]
    table = b"".join(digits(a, 1 << plan.alphabet_bits).to_bytes(plan.centers_bytes // plan.k, "little")
                     for a in centers)
    selectors, offsets, corrections = Stream(), bytearray(), Stream()
    payload = Stream()
    probes = promoted = 0
    for first in range(0, len(words), PAGE):
        page_offset = corrections.bits if plan.packed else len(corrections.data)
        flags = ids = 0
        for i, word in enumerate(words[first:first + PAGE]):
            if len(word) != WIDTH or min(word) < 0 or max(word) >= plan.c:
                raise ValueError("input must contain complete blocks of valid ranks")
            if plan.k:
                j, p, work = select(plan, word, masks)
                probes += work
                promoted += p
                ids |= j << (i * plan.selector_bits)
                data = _shifted_payload(plan, word, p, centers[j])
                if p:
                    flags |= 1 << i
                    corrections.put(p - int(plan.packed), plan.length_bits)
                    high = digits([x >> plan.b for x in word[:p]], plan.high)
                    corrections.put(high, plan.promoted_bits(p))
            elif plan.kind == "rotate":
                j, p = rotation(plan, word), plan.prefix
                probes += j + 1
                promoted += p
                high = digits([x >> plan.b for x in word[:p]], plan.high)
                selectors.put(high * plan.c + j, plan.fixed_dir_bits)
                data = _shifted_payload(plan, word, p, bytes([j]) * WIDTH)
            else:
                high, data = promised_fields(plan, word)
                selectors.put(high, plan.fixed_dir_bits)
            payload.put(data, plan.payload_bits)
        if plan.k:
            selectors.put(ids, plan.selector_bits * PAGE)
            offsets.extend(PATCH.pack(page_offset, flags))
    magic = MAGIC[plan.kind] + (b"2" if plan.packed else b"1")
    header = HEADER.pack(magic, plan.c - 1, plan.b, plan.t, plan.k, len(words), len(corrections.data))
    return b"".join((header, table, selectors.data, offsets, corrections.data, payload.data)), probes, promoted


class Reader:
    """Read one answer at a time with no retained source or decoded block."""

    def __init__(self, data):
        magic, c, b, t, k, self.blocks, patches = HEADER.unpack_from(data)
        kind = next((kind for kind, code in MAGIC.items() if magic[:3] == code), None)
        if kind is None or magic[3:] not in (b"1", b"2") or not self.blocks or self.blocks % PAGE or (not k and patches):
            raise ValueError("invalid directory layout")
        self.plan = plan = Plan(c + 1, b, t, k, kind, magic.endswith(b"2"))
        self.data = data
        self.start = HEADER.size + plan.centers_bytes
        self.ptr = self.start + self.blocks * (plan.selector_bits if k else plan.fixed_dir_bits) // 8
        self.extra = self.ptr + (self.blocks // PAGE * PATCH.size if k else 0)
        self.payload = self.extra + patches
        self.stride = plan.payload_bits
        if self.payload + self.blocks * self.stride // 8 != len(data):
            raise ValueError("unexpected image length")
        self.high_bits = [plan.promoted_bits(j) for j in range(t + 1)]
        self.length = plan.length_bits
        self.prefix = plan.prefix
        self.fixed = plan.fixed_dir_bits

    def charges(self):
        return (HEADER.size, self.plan.centers_bytes, self.ptr - self.start, self.extra - self.ptr,
                self.payload - self.extra, len(self.data) - self.payload)

    def _promotion(self, i):
        page, pos = divmod(i, PAGE)
        offset, flags = PATCH.unpack_from(self.data, self.ptr + page * PATCH.size)
        if not flags & (1 << pos):
            return 0, 0
        at = 8 * self.extra + (offset if self.plan.packed else 8 * offset)
        for _ in range((flags & ((1 << pos) - 1)).bit_count()):
            p = take(self.data, at, self.length) + int(self.plan.packed)
            at += self.length + self.high_bits[p]
        return take(self.data, at, self.length) + int(self.plan.packed), at + self.length

    def answer(self, i, j):
        """Return a ranked list and whether it belongs to the guaranteed fast path."""
        if not (0 <= i < self.blocks and 0 <= j < WIDTH):
            raise IndexError("column out of range")
        plan = self.plan
        base = 8 * self.payload + i * self.stride
        if plan.k:
            p, where = self._promotion(i)
        else:
            p, where = self.prefix, 8 * self.start + i * self.fixed
        if plan.kind == "rotate":
            high, a = divmod(take(self.data, where, self.fixed), plan.c)
        if j < p:
            tag = take(self.data, base + j * plan.b, plan.b)
            if plan.kind == "group":
                group = take(self.data, where, self.fixed)
                absent = group // plan.c ** (j >> plan.b) % plan.c
                return (absent + 1 + tag) % plan.c, True
            if plan.kind != "rotate":
                high = take(self.data, where, self.high_bits[p])
            upper = high // plan.high ** j % plan.high
            return (upper << plan.b) | tag, True
        if not plan.k and plan.kind != "rotate":
            tails = take(self.data, base + p * plan.b, self.stride - p * plan.b)
            return tails // plan.c ** (j - p) % plan.c, False
        if plan.k:
            k = take(self.data, 8 * self.start + i * plan.selector_bits, plan.selector_bits)
            pos = 8 * HEADER.size + (k * WIDTH + j) * plan.alphabet_bits
            a = take(self.data, pos, plan.alphabet_bits)
        tag = take(self.data, base + j * plan.b, plan.b)
        maximum = (1 << plan.b) - 1
        if tag < maximum:
            return (a + tag) % plan.c, True
        n = sum(take(self.data, base + x * plan.b, plan.b) == maximum for x in range(p, j))
        rest = WIDTH * plan.b
        v = take(self.data, base + rest, self.stride - rest)
        L = plan.c - maximum
        return (a + maximum + v // L ** n % L) % plan.c, False
