"""Immutable Elias–Fano ordinals with charged inverse lookup for deletions."""
from array import array
from dataclasses import dataclass


WORD = 64
FULL = (1 << WORD)-1


def size(bits):
    return (bits+WORD-1)//WORD


def lowbit(x):
    return (x & -x).bit_length()-1


class Words:
    """Packed unsigned words. Python wrappers and references are not charged bytes."""
    def __init__(self, count, stats):
        self.s = stats
        self.raw = array("Q", [0])*count
        if self.raw.itemsize != 8:
            raise ArithmeticError("requires 64-bit words")
        self.s["allocated_words"] += count

    def __getitem__(self, index):
        self.s["mask_reads"] += 1
        return self.raw[index]

    def __setitem__(self, index, value):
        self.s["mask_writes"] += 1
        self.raw[index] = value

    def read(self, start, width):
        if not width:
            return 0
        i, offset = divmod(start, WORD)
        value = self[i] >> offset
        if offset+width > WORD:
            value |= self[i+1] << (WORD-offset)
        return value & ((1 << width)-1)

    def add(self, start, value):
        """OR a field into its initially zero location."""
        if value:
            i, offset = divmod(start, WORD)
            self[i] |= (value << offset) & FULL
            rest = value >> (WORD-offset)
            if rest:
                self[i+1] |= rest

    def locate(self, width, left, right, key):
        while left < right:
            self.s["rank_comparisons"] += 1
            k = (left+right)//2
            x = self.read(k*width, width)
            if x == key:
                return k
            if x < key:
                left = k+1
            else:
                right = k
        raise ValueError("ordinal was absent at mask creation")


@dataclass(frozen=True)
class Layout:
    count: int
    width: int
    buckets: int
    block: int
    groups: int
    digits: int

    @classmethod
    def plan(cls, limit, count):
        # Each group spans p consecutive high buckets. A sampled count at
        # every word of groups and their packed bit planes locate a group.
        width = ((limit-1)//count).bit_length()
        unit = 1 << width
        buckets = (limit+unit-1)//unit
        block = max(1, width)
        groups = (buckets+block-1)//block
        digits = min(count, unit*block).bit_length()
        return cls(count, width, buckets, block, groups, digits)

    def slots(self):
        return self.count+self.buckets

    def words(self):
        return (size(self.count*self.width)+2*size(self.slots())
                +size(self.groups*self.digits)+size(self.groups))

    def plane(self, g):
        start = g//WORD*WORD
        return start*self.digits, min(WORD, self.groups-start)


class Ordinals:
    """Original positions survive all subsequent changes to the live bits."""
    def __init__(self, layout, ordered, append, stats):
        a = self.shape = layout
        self.s = stats
        self.lows = Words(size(a.count*a.width), stats)
        self.high = Words(size(a.slots()), stats)
        self.ranks = Words(size(a.slots()), stats)
        self.bases = Words(size(a.groups), stats)
        self.planes = Words(size(a.groups*a.digits), stats)
        stream = iter(ordered)
        x = next(stream, None)
        index = 0
        for g in range(a.groups):
            if g % WORD == 0:
                self.bases[g//WORD] = index
            initial = index
            while x is not None and x >> a.width < (g+1)*a.block:
                self.lows.add(index*a.width, x & ((1 << a.width)-1))
                pos = index+(x >> a.width)
                self.high.add(pos, 1)
                append(pos)
                index += 1
                x = next(stream, None)
            count = index-initial
            start, span = a.plane(g)
            while count:
                self.planes.add(start+span*lowbit(count)+g % WORD, 1)
                count &= count-1
        if index != a.count or x is not None:
            raise ValueError("cardinality mismatch")
        rank = 0
        for i in range(size(a.slots())):
            self.ranks[i] = rank
            rank += self.high[i].bit_count()
            self.s["mask_popcounts"] += 1

    def _start(self, g):
        rank = self.bases[g//WORD]
        prefix = g % WORD
        if prefix:
            start, span = self.shape.plane(g)
            for bit in range(self.shape.digits):
                rank += self.planes.read(start+span*bit, prefix).bit_count() << bit
                self.s["mask_popcounts"] += 1
        return rank+g*self.shape.block

    def _after(self, pos, count):
        """Position after skipping count bucket delimiters starting at pos."""
        if count == 0:
            return pos
        while True:
            word, offset = divmod(pos, WORD)
            zeros = (FULL ^ self.high[word]) & (FULL << offset)
            self.s["delimiter_words"] += 1
            self.s["mask_popcounts"] += 1
            available = zeros.bit_count()
            if available >= count:
                self.s["delimiter_steps"] += count
                for _ in range(count-1):
                    zeros &= zeros-1
                return word*WORD+lowbit(zeros)+1
            count -= available
            pos = (word+1)*WORD

    def encode(self, x):
        a = self.shape
        bucket = x >> a.width
        if bucket >= a.buckets:
            raise ValueError("ordinal outside mask")
        g, within = divmod(bucket, a.block)
        start = self._after(self._start(g), within)
        end = self._after(start, 1)
        bit = self.lows.locate(a.width, start-bucket, end-bucket-1, x & ((1 << a.width)-1))
        return bucket+bit

    def decode(self, pos):
        word, offset = divmod(pos, WORD)
        index = self.ranks[word]+(self.high[word] & ((1 << offset)-1)).bit_count()
        self.s["mask_popcounts"] += 1
        width = self.shape.width
        return ((pos-index) << width) | self.lows.read(index*width, width)
