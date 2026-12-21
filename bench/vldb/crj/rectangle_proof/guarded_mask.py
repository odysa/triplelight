"""Ordered, deletion-only obligation masks with fixed paid word arrays."""
from collections import Counter

from .guarded_ordinal import FULL, WORD, Layout, Ordinals, Words, lowbit, size


def _words(bits):
    return size(bits)*(3 if bits > WORD else 1)


class _Live:
    """Linked live words. An erased word retains its old forward link."""
    def __init__(self, bits, stats):
        self.s, self.n = stats, size(bits)
        self.head = self.n
        self.raw = Words(self.n, stats)
        if self.n > 1:
            self.prev = Words(self.n, stats)
            self.next = Words(self.n, stats)

    def append(self, pos):
        self.raw.add(pos, 1)

    def finish(self):
        for i in reversed(range(self.n)):
            if self.raw[i]:
                if self.n > 1:
                    self.prev[i] = self.n
                    self.next[i] = self.head
                    if self.head != self.n:
                        self.prev[self.head] = i
                self.head = i

    def erase(self, pos):
        word, bit = divmod(pos, WORD)
        before = self.raw[word]
        after = before & ~(1 << bit)
        if before == after:
            raise ValueError("ordinal already erased")
        self.raw[word] = after
        if after:
            return
        self.s["empty_words"] += 1
        left, right = (self.n, self.n) if self.n == 1 else (self.prev[word], self.next[word])
        if left == self.n:
            self.head = right
        else:
            self.next[left] = right
        if right != self.n:
            self.prev[right] = left

    def __iter__(self):
        word = self.head
        while word != self.n:
            self.s["walk_words"] += 1
            bits = self.raw[word]
            if not bits:
                self.s["stale_words"] += 1
            while bits:
                bit = lowbit(bits)
                yield word*WORD+bit
                # An ordinary visit can erase this and any future ordinal.
                bits = self.raw[word] & (FULL << (bit+1))
            word = self.n if self.n == 1 else self.next[word]


class _Flat:
    def __init__(self, limit, count, ordered, append, stats):
        self.count = count
        self.width = (limit-1).bit_length()
        self.keys = Words(size(self.width*count), stats)
        for i, x in enumerate(ordered):
            self.keys.add(i*self.width, x)
            append(i)

    def encode(self, x):
        return self.keys.locate(self.width, 0, self.count, x)

    def decode(self, pos):
        return self.keys.read(pos*self.width, self.width)


def _ordered(limit, count, values):
    previous, length = -1, 0
    for value in values:
        if not previous < value < limit or length == count:
            raise ValueError("expected increasing selected ordinals")
        yield value
        previous, length = value, length+1
    if length != count:
        raise ValueError("cardinality mismatch")


def prices(limit, count):
    if not 0 <= count <= limit < 1 << 62:
        raise ValueError("invalid ordinal domain")
    if not count:
        return {"empty": 0}
    shape = Layout.plan(limit, count)
    result = {"dense": _words(limit), "ef": shape.words()+_words(shape.slots())}
    if count <= WORD:
        result["flat"] = size((limit-1).bit_length()*count)+1
    return result


class Mask:
    """Public operations are construction, live size, ordered walk and erase."""
    def __init__(self, limit, count, values, stats=None, *, mode="auto"):
        self.s = stats if stats is not None else Counter()
        self.limit, self.count = limit, count
        options = prices(limit, count)
        if not count or mode == "auto":
            mode = min(options, key=options.get)
        self.mode, self.words = mode, options[mode]
        self.s["masks_"+mode] += 1
        ordered = _ordered(limit, count, values)
        self.codec = None
        if not count:
            next(ordered, None)
            return
        before = self.s["allocated_words"]
        if mode == "dense":
            self.live = _Live(limit, self.s)
            for x in ordered:
                self.live.append(x)
        elif mode == "flat":
            self.live = _Live(count, self.s)
            self.codec = _Flat(limit, count, ordered, self.live.append, self.s)
        elif mode == "ef":
            shape = Layout.plan(limit, count)
            self.live = _Live(shape.slots(), self.s)
            self.codec = Ordinals(shape, ordered, self.live.append, self.s)
        else:
            raise ValueError("unknown mask")
        self.live.finish()
        if self.s["allocated_words"]-before != self.words:
            raise ArithmeticError("mask charge drift")

    def erase(self, ordinal):
        if not self.count or not 0 <= ordinal < self.limit:
            raise ValueError("absent ordinal")
        self.s["mask_erases"] += 1
        self.live.erase(self.codec.encode(ordinal) if self.codec else ordinal)
        self.count -= 1

    def __iter__(self):
        if self.count:
            for pos in self.live:
                self.s["mask_values"] += 1
                yield self.codec.decode(pos) if self.codec else pos
