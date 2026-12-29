"""Bounded raw access and validation of TLRECT01/02 column encodings."""

from dataclasses import dataclass
from itertools import repeat
from struct import Struct

WORD = Struct("<Q")
PAGE = Struct("<QQ")
COLUMN = Struct("<QQQ")
MAX = (1 << 64) - 1


class Invalid(ValueError):
    """The input violates an image, source, or scan invariant."""


def require(ok, detail):
    if not ok:
        raise Invalid(detail)


def space(n, width):
    return 8 * ((n * width + 63) // 64)


def deltas(data, start, n, width):
    """Sequential blocks of 64 elements start at a word boundary."""
    if not width:
        yield from repeat(0, n)
        return
    mask = (1 << width) - 1
    for first in range(0, n, 64):
        count = min(n - first, 64)
        end = start + space(count, width)
        block = int.from_bytes(data[start:end], "little")
        for _ in range(count):
            yield block & mask
            block >>= width
        start = end


def verify_block(data, start, n, base, slope, width):
    require(base + slope * (n - 1) <= MAX, "value overflows u64")
    if not width:
        return 0
    padding = space(n, width) * 8 - n * width
    if padding:
        final = WORD.unpack_from(data, start + space(n, width) - 8)[0]
        require(final >> (64 - padding) == 0, "nonzero unused high bits")
    zero = False
    combined = 0
    for i, delta in enumerate(deltas(data, start, n, width)):
        if base + slope * i + delta > MAX:
            raise Invalid("value overflows u64")
        zero |= delta == 0
        combined |= delta
    require(zero, "base is not the minimum after subtracting slope")
    require(combined.bit_length() == width, "nonminimal width")
    return padding


@dataclass(frozen=True, slots=True)
class Packed:
    data: object
    n: int
    arg: int
    code: int
    directory: int
    start: int
    size: int

    def block(self, first):
        """Return payload byte offset, base, slope and residual width."""
        if self.code < 65:
            return self.start, self.arg, 0, self.code
        if self.code == 65:
            return self.start, self.arg, 1, 0
        page = first >> (self.code - 128)
        base, meta = PAGE.unpack_from(self.data, self.directory + PAGE.size * page)
        return self.start + 8 * (meta >> 8), base, (meta >> 7) & 1, meta & 127

    def blocks(self):
        if self.code <= 65:
            yield self.n, *self.block(0)
        else:
            length = 1 << (self.code - 128)
            for i in range(0, self.n, length):
                yield min(length, self.n - i), *self.block(i)

    def values(self):
        for count, start, base, slope, width in self.blocks():
            if not width:
                if slope:
                    yield from range(base, base + count)
                else:
                    yield from repeat(base, count)
            else:
                for i, delta in enumerate(deltas(self.data, start, count, width)):
                    yield base + i * slope + delta

    def __getitem__(self, i):
        if i < 0 or i >= self.n:
            raise Invalid("index outside packed column")
        start, base, slope, width = self.block(i)
        if self.code > 65:
            i &= (1 << (self.code - 128)) - 1
        predicted = base + slope * i
        if not width:
            return predicted
        word, shift = divmod(i * width, 64)
        at = start + 8 * word
        value = WORD.unpack_from(self.data, at)[0] >> shift
        if shift + width > 64:
            value |= WORD.unpack_from(self.data, at + 8)[0] << (64 - shift)
        return predicted + (value & ((1 << width) - 1))


class Reader:
    def __init__(self, data, version=2):
        self.data = data
        self.version = version
        self.offset = self.padding = self.sloped = 0
        self.encodings = {"packed": 0, "sequence": 0, "paged": 0}
        self.pages = {str(k): 0 for k in range(6, 11)}

    def reserve(self, size):
        at = self.offset
        require(size <= len(self.data) - at, f"truncated at byte {at}")
        self.offset = at + size
        return at

    def fields(self, layout):
        return layout.unpack_from(self.data, self.reserve(layout.size))

    def column(self, maximum):
        n, arg, code = self.fields(COLUMN)
        require(n <= maximum, "too many elements for this predicate")
        directory = self.offset
        if code <= 64:
            require(n or not (arg or code), "noncanonical empty column")
            size = space(n, code)
            self.encodings["packed"] += 1
        elif self.version != 2:
            raise Invalid("width over 64 in TLRECT01")
        elif code == 65:
            require(n >= 2, "sequence needs two elements")
            size = 0
            self.encodings["sequence"] += 1
        elif 134 <= code <= 138:
            require(n > 0, "empty paged column")
            shift = code - 128
            count = 1 + ((n - 1) >> shift)
            self.reserve(count * PAGE.size)
            size = arg * WORD.size
            self.encodings["paged"] += 1
            self.pages[str(shift)] += count
        else:
            raise Invalid("unknown column code")
        start = self.reserve(size)
        col = Packed(self.data, n, arg, code, directory, start, self.offset - directory)
        expected = start
        for count, at, base, slope, width in col.blocks():
            require(width <= 64, "page width over 64")
            require(at == expected, "noncontiguous page offset")
            expected += space(count, width)
            require(expected <= self.offset, "page beyond declared payload")
            self.padding += verify_block(self.data, at, count, base, slope, width)
            if code > 65:
                self.sloped += slope
        require(expected == self.offset, "unused words in declared payload")
        return col

    def ledger(self):
        return {
            "padding_bits_in_payload": self.padding,
            "encoding_counts": self.encodings,
            "pages_by_shift": self.pages,
            "slope_pages": self.sloped,
            "page_directory_bytes": sum(self.pages.values()) * PAGE.size,
        }
