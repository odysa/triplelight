"""Exact packed reads over existing frames, with optional bounded inverse advice."""

from bisect import bisect_left, bisect_right

from registry import access, probes, require, wire
from grid import STEP, Directory, Hints, eligible

PAGE = 8 * 4096


def strict_lower(axis, target):
    """Use page bases only on certified strictly increasing axes.

    The minimum residual from slope 0 or 1 is attained at the first
    integer, so the payload of other pages never needs to be opened.
    """
    if axis.code == 65:
        return min(axis.n, max(0, target - axis.base))
    if axis.code <= 64:
        return bisect_left(axis, target)
    pages = (axis.n + axis.span - 1) // axis.span

    def base(k):
        return int.from_bytes(
            axis.data.image.read("axes", axis.directory + 16 * k, 8), "little"
        )

    stop = bisect_left(range(pages), target, key=base) * axis.span
    return bisect_left(axis, target, max(0, stop - axis.span), min(stop, axis.n))


def mask(lane, w, lo, hi, x):
    """One set bit per equal field, in bit positions 0,w,2w,... ."""
    require(0 <= x < 1 << w and 0 <= lo <= hi, "comparison")
    if w == 0:
        return (1 << (hi - lo)) - 1
    bits = w * (hi - lo)
    if bits == 0:
        return 0
    raw = lane.slice(lo * w, bits)
    v = wire.field(raw, (lo * w) % 8, bits)
    flags = ((1 << bits) - 1) // ((1 << w) - 1)
    different = v ^ (x * flags)
    # OR exactly w successive bits. No cross-field carry or borrow.
    any_bit, covered = different, 1
    while covered < w:
        shift = min(covered, w - covered)
        any_bit |= any_bit >> shift
        covered += shift
    return flags & ~any_bit


def bit_at(v, k):
    require(0 <= k < v.bit_count(), "mask select")
    base = 0
    while k:
        half = v.bit_length() // 2
        low = v & ((1 << half) - 1)
        n = low.bit_count()
        if k < n:
            v = low
        else:
            k -= n
            base += half
            v >>= half
    return base + (v & -v).bit_length() - 1


def pick(lane, w, value, lo, hi, local, mass):
    require(0 <= local < mass <= hi - lo, "local target")
    if mass == hi - lo:
        return lo + local
    reverse = local > mass - 1 - local
    remaining = mass - 1 - local if reverse else local
    require(w > 0, "nonuniform width zero")
    base = 8 * lane.at
    while lo < hi:
        # Include fields straddling the next page cut. If the first
        # fragment is <64 B merge it with the following page.
        if reverse:
            cut = (base + hi * w - 1) // PAGE * PAGE
            if base + hi * w - cut < 512:
                cut -= PAGE
            a, b = max(lo, (cut - base) // w), hi
            hi = a
        else:
            cut = ((base + lo * w) // PAGE + 1) * PAGE
            if cut - base - lo * w < 512:
                cut += PAGE
            a, b = lo, min(hi, (cut - base + w - 1) // w)
            lo = b
        require(a < b, "stalled select")
        m = mask(lane, w, a, b, value)
        got = m.bit_count()
        if remaining < got:
            k = got - 1 - remaining if reverse else remaining
            return a + bit_at(m, k) // w
        remaining -= got
    raise ValueError("missing occurrence")


class Vector:
    """Locate only this label's Elias–Fano record from the cheaper group end."""

    def __init__(self, f, x, start, end):
        self.d = d = end - start
        self.t = t = f.q - 1
        self.values = []
        if not t:
            return
        first = x // f.r * f.r
        last = min(f.g, first + f.r)
        length = wire.length(d, t)
        if x - first <= last - 1 - x:
            bit = f.walk.item(first // f.r - 1, 64) if first else 0
            if first < x:
                before = f.start(first)
                for z in f.e.values(first, x):
                    require(z > before, "prefix degrees")
                    bit += wire.length(z - before, t)
                    before = z
        else:
            bit = (f.walk.item(x // f.r, 64) if last < f.g else f.hist.bits) - length
            before = end
            for z in f.e.values(x + 1, last) if x + 1 < last else ():
                require(z > before, "suffix degrees")
                bit -= wire.length(z - before, t)
                before = z
        raw = f.hist.slice(bit, length)
        m, low, high = wire.width(d, t)
        upper = wire.field(raw, bit % 8 + m * low, high)
        require(upper.bit_count() == m, "record unary")
        for i in range(m):
            v = (((upper & -upper).bit_length() - 1 - i) << low) | wire.field(
                raw, bit % 8 + i * low, low
            )
            require(
                v <= max(d, t) and (not self.values or v >= self.values[-1]), "record order"
            )
            self.values.append(v)
            upper &= upper - 1

    def ends(self, j):
        if self.d <= self.t:
            return bisect_left(self.values, j), bisect_right(self.values, j)
        return (self.values[j - 1] if j else 0, self.values[j] if j < self.t else self.d)

    def target(self, k):
        return self.values[k] if self.d <= self.t else bisect_right(self.values, k)


class Reader(access.Reader):
    def __init__(self, image, p, advice=None):
        self.extents = {}
        super().__init__(image, p)
        self.index = image.index
        self.advice = advice if eligible(self.n, self.mode) else None
        self.directory = None
        self.vectors = {}

    def info(self):
        if self.advice and self.directory is None:
            self.directory = Hints(*self.advice, self, self.index)
        return self.directory

    def posting(self, x):
        require(0 <= x < self.g, "posting")
        if x not in self.extents:
            a, z = self.start(x), self.start(x + 1)
            require(0 <= a < z <= self.n, "posting extent")
            self.extents[x] = a, z
        return self.extents[x]

    def degree(self, x):
        a, z = self.posting(x)
        return z - a

    def lookup(self, o):
        require(0 <= o <= wire.MAX, "object ID")
        if self.mode == "I":
            return super().lookup(o)
        x = strict_lower(self.o, o)
        return x if x < self.g and self.o[x] == o else None

    def vector(self, x):
        if x not in self.vectors:
            self.vectors[x] = Vector(self, x, *self.posting(x))
        return self.vectors[x]

    def anchor_zero(self, i):
        """A known cold prefix at a frame, block, or microblock boundary."""
        if i == 0 or i == self.n:
            return 0 if not i else self.cold
        if i % self.block == 0:
            return self.cold_before(i // self.block)
        require(i % STEP == 0 and self.advice, "cold cut")
        return self.info().zeros.item(i // STEP - 1, 32)

    def near(self, i):
        step = min(STEP, self.block) if self.advice else self.block
        a = i // step * step
        b = min(a + step, self.n)
        return min((a, b), key=lambda k: abs(i - k))

    def cold_at(self, i):
        j = self.near(i)
        v = self.anchor_zero(j)
        if i != j:
            zeros = mask(self.main, 2, min(i, j), max(i, j), 0).bit_count()
            v += zeros if i > j else -zeros
        require(0 <= v <= self.cold, "cold rank")
        return v

    def label(self, i):
        require(0 <= i < self.n, "PSO")
        if self.mode != "H":
            return super().label(i)
        tag = self.main.item(i, 2)
        if tag:
            return self.hot[tag - 1]
        k = self.cold_at(i)
        require(k < self.cold, "cold label")
        x = self.tail.item(k, self.tw)
        for y in self.hot:
            x += x >= y
        require(x < self.g, "slot label")
        return x

    def at(self, order, i):
        if order != "pos" or self.mode == "I":
            return super().at(order, i)
        require(0 <= i < self.n, "POS")
        x = 0 if i == 0 else (self.g - 1 if i == self.n - 1 else strict_lower(self.e, i + 1))
        slot = self.select(x, i - self.posting(x)[0])
        return self.s[slot], self.p, self.o[x]

    def code(self, x):
        if self.mode == "F":
            return x
        if x in self.hot:
            return self.hot.index(x) + 1
        return None

    def window(self, x, lo, hi):
        """Compute the matching field bits plus an address function for this interval."""
        require(0 <= lo <= hi <= self.n and hi - lo <= self.block, "window")
        tag = self.code(x)
        if tag is not None:
            m = mask(self.main, self.w, lo, hi, tag)
            return m.bit_count(), lambda k: lo + bit_at(m, k) // max(1, self.w)
        # Rank only one boundary. The two-bit mask gives all cold
        # addresses in this interval. A known absent cold label never
        # reads the tail payload.
        z = mask(self.main, 2, lo, hi, 0)
        n = z.bit_count()
        if not self.tw or not n:
            return n, lambda k: lo + bit_at(z, k) // 2
        if abs(self.near(lo) - lo) <= abs(self.near(hi) - hi):
            start = self.cold_at(lo)
        else:
            start = self.cold_at(hi) - n
        m = mask(self.tail, self.tw, start, start + n, x - bisect_left(self.hot, x))
        return m.bit_count(), lambda k: lo + bit_at(z, bit_at(m, k) // self.tw) // 2

    def select(self, x, k):
        if self.mode == "I":
            return super().select(x, k)
        a, z = self.posting(x)
        require(0 <= k < z - a, "select rank")
        if z - a == self.n:
            return k
        lo, hi, first, last = 0, self.n, 0, z - a
        if self.advice:
            gap = self.info().axis(x, a, z).select(k)
            if isinstance(gap, int):
                return gap
            lo, hi, first, mass = gap
            last = first + mass
        if lo // self.block != (hi - 1) // self.block:
            v = self.vector(x)
            j = v.target(k)
            before, after = v.ends(j)
            lo = max(lo, j * self.block)
            hi = min(hi, (j + 1) * self.block)
            first, last = max(first, before), min(last, after)
        local, mass = k - first, last - first
        require(0 <= local < mass <= hi - lo, "select bracket")
        if mass == hi - lo:
            return lo + local
        tag = self.code(x)
        if tag is not None:
            return pick(self.main, self.w, tag, lo, hi, local, mass)
        if not self.tw:
            return pick(self.main, 2, 0, lo, hi, local, mass)
        # Search the compressed cold lane before mapping its one answer
        # through select-zero on the two-bit lane. No hot expansion.
        c, d = self.cold_at(lo), self.cold_at(hi)
        u = pick(self.tail, self.tw, x - bisect_left(self.hot, x), c, d, local, mass)
        return pick(self.main, 2, 0, lo, hi, u - c, d - c)

    def rank(self, x, i):
        if self.mode == "I":
            return super().rank(x, i)
        require(0 <= x < self.g and 0 <= i <= self.n, "rank")
        if i == 0 or i == self.n:
            return self.degree(x) if i else 0
        j = i // self.block
        lo, hi = j * self.block, min(self.n, (j + 1) * self.block)
        first, last = self.vector(x).ends(j)
        mass = last - first
        if not mass or i == lo:
            return first
        if self.advice and mass < hi - lo:
            grid = self.info().axis(x, *self.posting(x))
            lo, hi, first, mass = grid.narrow(i, lo, hi, first, mass)
        require(0 <= mass <= hi - lo and lo <= i <= hi, "rank residual")
        if mass == hi - lo:
            return first + i - lo
        if not mass or i == lo:
            return first
        if i == hi:
            return first + mass
        if i - lo <= hi - i:
            count = self.window(x, lo, i)[0]
        else:
            count = mass - self.window(x, i, hi)[0]
        require(0 <= count <= mass, "local mass")
        return first + count

    def has(self, s, o):
        # Ordered PSO rows are distinct within one subject.
        require(0 <= s <= wire.MAX and 0 <= o <= wire.MAX, "terms")
        x = self.lookup(o)
        if x is None:
            return False
        a = bisect_left(self.s, s)
        if a == self.n or self.s[a] != s:
            return False
        z = bisect_right(self.s, s, a + 1, min(a + self.g, self.n))
        if z - a == self.g:
            return True
        if z - a <= self.block:
            return self.window(x, a, z)[0] != 0
        i = bisect_left(range(a, z), x, key=self.label)
        return i < z - a and self.label(a + i) == x


def bounded(a, b, op, args):
    """The join requests only local outer matches. Preserve multiplicities."""
    if op.startswith("member_"):
        return a.has(*args)
    if not op.startswith(("count_", "star_", "cross_")):
        return probes.execute(a, b, op, args)
    o, lo, hi = args[:3]
    require(0 <= lo <= hi <= a.n, "answer window")
    if hi - lo > a.block:
        return probes.execute(a, b, op, args)
    x = a.lookup(o)
    count, select = (0, None) if x is None or lo == hi else a.window(x, lo, hi)
    if op.startswith("count_"):
        return count
    k = args[3]
    require(k >= 0, "answer rank")
    y = x if a is b else b.lookup(o) if count else None
    d = b.degree(y) if count and y is not None else 0
    total = count * d
    if k >= total:
        return dict(count=total, answer=None)
    u, v = divmod(k, d)
    left = select(u)
    right = select(v) if a is b and count == d else b.select(y, v)
    s = a.s[left]
    return dict(count=total, answer=(s, o, s if b is a and left == right else b.s[right]))


def attempt(fd, row, partner, op, args, arm, side=None):
    if row["mode"] == "I":
        return probes.attempt(fd, "coarse", row, partner, op, args)
    image = Directory(fd)
    hints = wire.Image(side[0]) if side and arm in ("grid", "large") else None
    try:
        advice = (hints, side[1]) if hints else None

        def open_frame(p):
            f = Reader(image, p, advice)
            if arm == "large" and f.advice:
                span = min(f.block, f.n)
                bits = span * f.w
                if f.mode == "H":
                    bits += min(span, f.cold) * f.tw
                if bits <= 2 * PAGE:
                    f.advice = None
            return f

        a = open_frame(row["p"])
        require(
            (a.mode, a.n, a.g, a.b, a.r)
            == (row["mode"], row["n"], row["g"], row["b"], row["R"]),
            "unexpected geometry",
        )
        cross = op.startswith("cross_")
        b = open_frame(partner) if cross else a
        invoke = probes.execute if arm == "point" else bounded
        value = invoke(a, b, op, args)
        answer = {"value": value}
    except (ValueError, IndexError, ArithmeticError, OSError) as exc:
        answer = {"error": type(exc).__name__ + " " + str(exc)[:160]}
    if hints and hints.calls:
        answer["advice"] = hints.report()
    answer["cost"] = image.report()
    return answer
