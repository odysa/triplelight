"""Rank and select directly against an immutable, previously validated coarse image."""

import argparse
from bisect import bisect_left, bisect_right
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wire import MAX, Frame, Image, check, field, length, width


class Group:
    """Hold one histogram group and record offsets. No per-edge inverse cache."""

    def __init__(self, f, r):
        self.t = f.q - 1
        self.first = r * f.r
        stop = min(f.g, self.first + f.r)
        lo = f.walk.item(r - 1, 64) if r else 0
        hi = f.walk.item(r, 64) if stop < f.g else f.hist.bits
        count = stop - self.first
        check(count > 0 and 0 <= hi - lo <= length(f.n - f.g + count, count * self.t), "group width")
        self.raw = f.hist.slice(lo, hi - lo)
        self.records = []
        cursor = lo
        prev = f.start(self.first)
        for end in f.e.values(self.first, stop):
            check(prev < end <= f.n, "degree")
            self.records.append((cursor - lo + (lo & 7), end - prev))
            cursor += length(end - prev, self.t)
            prev = end
        check(cursor == hi, "histogram walk")

    def vector(self, x):
        k = x - self.first
        check(0 <= k < len(self.records), "outside group")
        bit, d = self.records[k]
        m, low, h = width(d, self.t)
        high = field(self.raw, bit + m * low, h)
        check(high.bit_count() == m, "unary length")
        values = []
        for i in range(m):
            upper = (high & -high).bit_length() - 1 - i
            v = (upper << low) | field(self.raw, bit + i * low, low)
            check(v <= max(d, self.t) and (not values or values[-1] <= v), "prefix order")
            values.append(v)
            high &= high - 1
        return d, values

    def endpoints(self, x, j):
        d, values = self.vector(x)
        if d <= self.t:
            return bisect_left(values, j), bisect_right(values, j)
        return (values[j - 1] if j else 0, values[j] if j < self.t else d)

    def target(self, x, k):
        d, values = self.vector(x)
        check(0 <= k < d, "occurrence rank")
        if d <= self.t:
            j = values[k]
            return j, k - bisect_left(values, j)
        j = bisect_right(values, k)
        return j, k - (values[j - 1] if j else 0)

    def counts(self, j):
        for x in range(self.first, self.first + len(self.records)):
            a, b = self.endpoints(x, j)
            yield x, b - a


class Reader(Frame):
    def lookup(self, o):
        check(0 <= o <= MAX, "object ID")
        x = bisect_left(self.o, o)
        return x if x < self.g and self.o[x] == o else None

    def anchor(self, j, r):
        start = self.samples.item((r - 1) * self.q + j, self.b + 1) if r else 0
        check(start <= self.span(j), "inverse sample")
        return start

    def cold_before(self, j):
        return self.samples.item(j - 1, 32) if j else 0

    def label(self, i):
        check(0 <= i < self.n, "PSO ordinal")
        j, k = divmod(i, self.block)
        if self.mode == "I":
            lane = self.main.slice(j * self.block * self.b, self.span(j) * self.b)
            t = next((t for t in range(self.span(j)) if field(lane, t * self.b, self.b) == k), None)
            check(t is not None, "missing local slot")
            r = bisect_right(range(1, 1 + (self.g - 1) // self.r), t, key=lambda a: self.anchor(j, a))
            pos = self.anchor(j, r)
            for x, count in Group(self, r).counts(j):
                pos += count
                if pos > t:
                    return x
            raise ValueError("uncovered local slot")
        x = self.main.item(i, self.w)
        if self.mode == "H":
            if x:
                return self.hot[x - 1]
            # Count nonzero two-bit roots strictly before the local slot.
            raw = self.main.slice(2 * j * self.block, 2 * k)
            roots = int.from_bytes(raw, "little") & ((1 << (2 * k)) - 1)
            used = ((roots | (roots >> 1)) & int.from_bytes(b"\x55" * len(raw), "little")).bit_count()
            index = self.cold_before(j) + k - used
            check(index < self.cold, "cold ordinal")
            x = self.tail.item(index, self.tw)
            for hot in self.hot:
                x += int(x >= hot)
        check(x < self.g, "object ordinal")
        return x

    def matches(self, x, j, stop):
        """F/H local positions strictly before stop, in increasing slot order."""
        lane = self.main.slice(j * self.block * self.w, stop * self.w)
        if self.mode == "F":
            for i in range(stop):
                if field(lane, i * self.w, self.w) == x:
                    yield i
        elif x in self.hot:
            tag = 1 + self.hot.index(x)
            for i in range(stop):
                if field(lane, i * 2, 2) == tag:
                    yield i
        else:
            offset = self.cold_before(j)
            skip = (offset * self.tw) & 7
            last = self.cold_before(j + 1) if j + 1 < self.q else self.cold
            check(0 <= last - offset <= self.span(j) and last <= self.cold, "cold sample")
            count = min(stop, last - offset)
            tail = self.tail.slice(offset * self.tw, count * self.tw)
            wanted = x - bisect_left(self.hot, x)
            t = 0
            for i in range(stop):
                if field(lane, i * 2, 2) == 0:
                    check(t < count, "cold prefix")
                    if field(tail, skip + t * self.tw, self.tw) == wanted:
                        yield i
                    t += 1

    def inverse_start(self, group, x, j):
        pos = self.anchor(j, x // self.r)
        for key, count in group.counts(j):
            check(pos + count <= self.span(j), "posting span")
            if key == x:
                return j * self.block + pos
            pos += count
        raise ValueError("group does not contain object")

    def select(self, x, k):
        """Map the k-th occurrence of object ordinal x to its PSO ordinal."""
        check(0 <= x < self.g, "object ordinal")
        group = Group(self, x // self.r)
        j, local = group.target(x, k)
        if self.mode == "I":
            start = self.inverse_start(group, x, j)
            slot = self.main.item(start + local, self.b)
            check(slot < self.span(j), "local residual")
            return j * self.block + slot
        for t, slot in enumerate(self.matches(x, j, self.span(j))):
            if t == local:
                return j * self.block + slot
        raise ValueError("missing occurrence")

    def rank(self, x, i):
        """Occurrences of object ordinal x in PSO slots [0,i)."""
        check(0 <= i <= self.n and 0 <= x < self.g, "rank range")
        if i == 0 or i == self.n:
            return 0 if not i else self.degree(x)
        j, k = divmod(i, self.block)
        group = Group(self, x // self.r)
        before, end = group.endpoints(x, j)
        if not k or before == end:
            return before
        if self.mode == "I":
            start = self.inverse_start(group, x, j)
            return before + bisect_left(
                range(end - before), k, key=lambda t: self.main.item(start + t, self.b)
            )
        n = sum(1 for _ in self.matches(x, j, k))
        check(n <= end - before, "rank mismatch")
        return before + n

    def member(self, subject, o):
        check(0 <= subject <= MAX and 0 <= o <= MAX, "term IDs")
        lo = bisect_left(self.s, subject)
        if lo == self.n or self.s[lo] != subject:
            return False
        hi = bisect_right(self.s, subject, lo)
        _, begin, end = self.interval(o, lo, hi)
        check(0 <= end - begin <= 1, "duplicate triple")
        return end > begin

    def at(self, order, i):
        check(order in ("pso", "pos") and 0 <= i < self.n, "order or ordinal")
        if order == "pso":
            slot, x = i, self.label(i)
        else:
            x = bisect_right(self.e, i)
            slot = self.select(x, i - self.start(x))
        return self.s[slot], self.p, self.o[x]

    def interval(self, o, lo, hi):
        check(0 <= lo <= hi <= self.n, "PSO interval")
        x = self.lookup(o)
        if x is None:
            return x, 0, 0
        begin, end = self.rank(x, lo), self.rank(x, hi)
        check(begin <= end, "rank order")
        return x, begin, end


def star(a, b, o, lo, hi, k):
    """Select one ordered incoming-star answer for this center and outer PSO interval."""
    check(k >= 0, "negative answer rank")
    x, left, right = a.interval(o, lo, hi)
    y = b.lookup(o)
    degree = b.degree(y) if y is not None else 0
    total = (right - left) * degree
    if k >= total:
        return dict(count=total, answer=None)
    u, v = divmod(k, degree)
    i = a.select(x, left + u)
    check(lo <= i < hi, "outer address")
    return dict(count=total, answer=(a.s[i], o, b.s[b.select(y, v)]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("predicate", type=int)
    cmd = parser.add_subparsers(dest="command", required=True)
    for name, fields in [
        ("pso", "i"),
        ("pos", "i"),
        ("select", "x k"),
        ("rank", "x i"),
        ("member", "s o"),
        ("count", "o lo hi"),
        ("star", "o partner lo hi k"),
    ]:
        sub = cmd.add_parser(name)
        for key in fields.split():
            sub.add_argument(key, type=int)
    args = parser.parse_args()
    with args.file.open("rb", buffering=0) as file:
        image = Image(file.fileno())
        try:
            a = Reader(image, args.predicate)
            if args.command == "select":
                result = a.select(args.x, args.k)
            elif args.command == "rank":
                result = a.rank(args.x, args.i)
            elif args.command == "member":
                result = a.member(args.s, args.o)
            elif args.command == "count":
                _, start, end = a.interval(args.o, args.lo, args.hi)
                result = end - start
            elif args.command == "star":
                b = a if args.partner == a.p else Reader(image, args.partner)
                result = star(a, b, args.o, args.lo, args.hi, args.k)
            else:
                result = a.at(args.command, args.i)
        except (ValueError, OSError) as exc:
            print(json.dumps(dict(error=str(exc), cost=image.report())), file=sys.stderr)
            raise SystemExit(2) from None
        print(json.dumps(dict(mode=a.mode, result=result, cost=image.report()), sort_keys=True))


if __name__ == "__main__":
    main()
