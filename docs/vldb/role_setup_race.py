"""Incremental ordinal construction interleaved with chronological unsorted and Finger probes."""

from collections import Counter
from dataclasses import dataclass

from .role_costs import require
from .role_finger import low


class Slices:
    """Bit-slice encounter ordinals. The bit positions of every slice are sorted ranks."""

    def __init__(self, order, fees):
        d = (len(order)-1).bit_length()
        self.fees = fees
        width = next(w for w in (16, 32, 64, 128) if len(order) <= w)
        self.masks = [0]*d
        for rank, original in enumerate(order):
            for j in range(d):
                self.masks[j] |= ((original >> j) & 1) << rank
        fees.update(slice_build_reads=len(order), slice_payload=d*(width//8),
                    slice_fill=len(order)*d)

    def after(self, active, start):
        if not start:
            return active
        greater = 0
        for j in reversed(range(len(self.masks))):
            self.fees["slice_threshold"] += 1
            high = self.masks[j] & active
            if (start >> j) & 1:
                active = high
            else:
                greater |= high
                active ^= high
        return greater | active

    def first(self, candidates):
        require(candidates, "empty suffix")
        for high in reversed(self.masks):
            self.fees["slice_tests"] += 1
            lower = candidates & ~high
            if lower:
                candidates = lower
        return candidates.bit_length()-1


class Order:
    """Insertion comparisons suspend after one midpoint. Shifts and the final inverse are billed."""

    def __init__(self, keys, fees, sliced=False):
        require(len(keys) <= 128 and len(keys) == len(set(keys)), "expect present, distinct minimum IDs")
        self.keys = tuple(keys)
        self.full = low(len(keys))
        self.fees = fees
        self.sliced = sliced
        self.order = []
        self.inverse = []
        self.l = self.r = 0
        if keys:
            self.place()
        else:
            self.ready = True

    def place(self):
        j = len(self.order)
        self.fees["setup_writes"] += 1+j-self.l
        self.fees["shift_reads"] += j-self.l
        self.order.insert(self.l, j)
        self.l, self.r = 0, j+1
        self.ready = self.r == len(self.keys)
        if self.ready:
            self.inverse = [0]*self.r
            for rank, i in enumerate(self.order):
                self.inverse[i] = rank
            self.fees["setup_writes"] += self.r
            self.fees["sort_index_reads"] += self.r
            if self.sliced:
                self.slices = Slices(self.order, self.fees)

    def step(self):
        require(not self.ready, "setup finished")
        j = len(self.order)
        mid = (self.l+self.r)//2
        self.fees["setup"] += 1
        self.fees["sort_index_reads"] += 1
        if self.keys[self.order[mid]] < self.keys[j]:
            self.l = mid+1
        else:
            self.r = mid
        if self.l == self.r:
            self.place()

    def move(self, bits):
        """Iterate each nonzero position exactly once, returning old and new singletons."""
        require(self.ready, "unfinished permutation")
        while bits:
            old = bits & -bits
            yield old, 1 << self.inverse[old.bit_length()-1]
            bits ^= old

    def sorted_key(self, rank):
        self.fees["sorted_index_reads"] += 1
        self.fees["finger"] += 1
        self.last_position = self.order[rank]
        return self.keys[self.last_position]


@dataclass
class Register:
    seen: int = 0
    flags: int = 0
    last: int | None = None

    def convert(self, axis):
        mask = flags = 0
        for old, bit in axis.move(self.seen | self.flags):
            axis.fees["register_reads"] += 1
            if old & self.seen:
                mask |= bit
            if old & self.flags:
                flags |= bit
        last_hit = (mask & flags).bit_length()
        self.flags = flags | (low(last_hit) & ~mask)
        self.seen = mask


@dataclass(frozen=True)
class Decision:
    issue: int | None
    passed: int


class Scan:
    """Read the original encounter sequence. The pending comparisons stay private until the verdict."""

    def __init__(self, axis, cursor):
        self.at = 0
        self.old = 0
        self.passed = 0
        self.rest = None
        self.axis = axis
        self.cursor = cursor
        self.remaining = (axis.full ^ cursor.seen).bit_count()

    def position(self):
        a = self.axis
        if a.ready and a.sliced:
            if self.rest is None:
                self.rest = a.slices.after(a.full ^ self.cursor.seen, self.at)
            rank = a.slices.first(self.rest)
            self.rest ^= 1 << rank
            i = a.order[rank]
            a.fees["scan_index_reads"] += 1
        elif a.ready:
            while True:
                i = self.at
                self.at += 1
                rank = a.inverse[i]
                a.fees["scan_index_reads"] += 1
                a.fees["membership"] += 1
                if not self.cursor.seen & (1 << rank):
                    break
        else:
            unseen = a.full & ~(self.cursor.seen | low(self.at))
            i = rank = (unseen & -unseen).bit_length()-1
            a.fees["before_membership_plain"] += i-self.at+1
            a.fees["before_extract"] += 1
            self.at = i+1
        return i, rank

    def step(self, x):
        require(self.remaining > 0, "empty scan")
        a = self.axis
        i, rank = self.position()
        self.remaining -= 1
        a.fees["linear"] += 1
        a.fees["before_conversion"] += int(not a.ready)
        if a.keys[i] == x:
            return Decision(rank, low(rank+1) if a.ready else self.old)
        if a.keys[i] < x:
            if a.ready:
                self.passed |= 1 << rank
            else:
                self.old |= 1 << rank
        if self.remaining:
            return None
        if a.ready:
            for _, bit in a.move(self.old):
                self.passed |= bit
                a.fees["pending_reads"] += 1
        return Decision(None, self.passed if a.ready else self.old)


def ordered(axis, cursor, x):
    """One three-way key comparison per yield. None means the next paid step is still needed."""
    live = axis.full & ~(cursor.seen | cursor.flags)
    if not live:
        return
    lo, hi = (live & -live).bit_length()-1, live.bit_length()-1
    key = axis.sorted_key(lo)
    if x <= key or lo == hi:
        yield Decision(lo if x == key else None, low(lo+int(x >= key)))
        return
    yield None
    key = axis.sorted_key(hi)
    if x >= key or live.bit_count() == 2:
        yield Decision(hi if x == key else None, low(hi+int(x >= key)))
        return
    yield None
    lo += 1
    while lo < hi:
        mid = (lo+hi)//2
        key = axis.sorted_key(mid)
        if x == key:
            yield Decision(mid if live & (1 << mid) else None, low(mid+1))
            return
        if x < key:
            hi = mid
        else:
            lo = mid+1
        yield Decision(None, low(lo)) if lo == hi else None


class Race:
    """One copy per orientation. Call open, emit and close in their actual order."""

    def __init__(self, keys, cap=9, sliced=False, *, order=Order):
        self.fees = Counter()
        self.axis = order(keys, self.fees, sliced)
        self.cursors = {}
        self.credit = 0
        self.cap = cap
        require(0 <= cap <= 9, "credit cap")

    def open(self, root):
        require(root not in self.cursors, "already open")
        self.cursors[root] = Register()

    def close(self, root):
        del self.cursors[root]

    def sorted_state(self, clock):
        return self.axis.ready

    def visible(self, root, occurrence, literal):
        clock, axis = self.cursors[root], self.axis
        ranked = self.sorted_state(clock)
        rank = axis.inverse[occurrence] if ranked else occurrence
        self.fees["direct_index_reads"] += int(ranked)
        bit = 1 << rank
        if not clock.seen & bit:
            return False
        if clock.flags & bit:
            self.fees["direct_comparisons"] += 1
            return literal <= clock.last
        return True

    def activate(self, scan):
        width = next(w for w in (16, 32, 64, 128) if len(self.axis.keys) <= w)
        for cursor in self.cursors.values():
            self.fees["headers"] += 1
            if cursor.seen | cursor.flags:
                cursor.convert(self.axis)
                self.fees["conversion_writes"] += width//4

    def begin(self, clock):
        return Scan(self.axis, clock)

    def reserve(self, ordered_hit):
        return 0

    def decide(self, clock, x):
        axis = self.axis
        scan = self.begin(clock)
        while not axis.ready:
            answer = scan.step(x)
            if answer is not None and answer.issue is not None:
                return answer
            axis.step()
            if axis.ready:
                self.activate(scan)
                self.fees["switch_pending"] = scan.old.bit_count()
            if answer is not None:
                if not axis.ready:
                    return answer
                shifted = 0
                for _, bit in axis.move(scan.old):
                    shifted |= bit
                    self.fees["pending_reads"] += 1
                return Decision(None, shifted)
        base = scan.remaining
        if not axis.full & ~(clock.seen | clock.flags):
            return Decision(None, 0)
        ordered_steps = ordered(axis, clock, x)
        used = spent = 0
        while True:
            result = next(ordered_steps)
            spent += 1
            if result is not None:
                self.fees["ordered_wins"] += 1
                reserved = self.reserve(result.issue is not None)
                lower = base if result.issue is None else used + 1
                break
            self.fees["credit_tests"] += 1
            if spent > self.credit + 2*used:
                result = scan.step(x)
                spent += 1
                used += 1
                if result is not None:
                    self.fees["linear_wins"] += 1
                    self.fees["discarded_probes"] += spent-used
                    reserved = 0
                    lower = used
                    break
        balance = self.credit + 2*lower - spent - reserved
        self.fees["reserved"] += reserved
        require(balance >= 0, "insufficient reserve")
        self.credit = min(self.cap, balance)
        return result

    def emit(self, root, literal, leader=True):
        clock = self.cursors[root]
        clock.last = literal
        if literal is None:
            clock.flags = 0
            return
        if not leader or clock.seen == self.axis.full:
            return
        self.fees["leaders"] += 1
        answer = self.decide(clock, literal)
        clock.flags |= answer.passed & ~clock.seen
        if answer.issue is not None:
            bit = 1 << answer.issue
            require(not clock.seen & bit, "duplicate issue")
            self.fees["issued"] += 1
            clock.flags |= bit
            clock.seen |= bit
