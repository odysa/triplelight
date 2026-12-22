"""Lazy migration of direct ranks with a bounded encounter cache and interruptible movement."""

from dataclasses import dataclass
from .role_costs import require
from .role_finger import low
from .role_setup_race import Order, Race, Register, Scan


class Builder(Order):
    """Each step is one three-way comparison or one ordinal byte write."""

    def __init__(self, keys, fees, sliced=False):
        require(not sliced and len(keys) <= 128 and len(keys) == len(set(keys)), "invalid axis")
        self.keys = tuple(keys)
        self.full = low(len(keys))
        self.order = [None]*len(keys)
        self.inverse = [None]*len(keys)
        self.fees = fees
        self.sliced = False
        self.ready = not keys
        self.work = self.install()

    def install(self):
        for j, key in enumerate(self.keys):
            lo, hi = 0, j
            while lo < hi:
                mid = (lo+hi)//2
                self.fees["setup"] += 1
                self.fees["sort_index_reads"] += 1
                if self.keys[self.order[mid]] < key:
                    lo = mid+1
                else:
                    hi = mid
                yield
            for i in range(j, lo, -1):
                self.order[i] = self.order[i-1]
                self.fees["shift_reads"] += 1
                self.fees["setup_writes"] += 1
                yield
            self.order[lo] = j
            self.fees["setup_writes"] += 1
            yield
        for rank, j in enumerate(self.order):
            self.inverse[j] = rank
            self.fees["sort_index_reads"] += 1
            self.fees["setup_writes"] += 1
            self.ready = rank+1 == len(self.keys)
            yield

    def step(self):
        next(self.work)
        self.fees["paced_writes"] = self.fees["setup_writes"]


EMPTY = 1 + (1 << 7)
ENTRIES = low(56)
UNIT = ENTRIES//127


def find_field(word, position):
    """First matching seven-bit field, ignoring all fields above the last active entry."""
    x = word ^ (position*UNIT)
    test = (x-UNIT) & ~x & (UNIT << 6)
    return ((test & -test).bit_length()//7)-1


def length(entries):
    return 0 if entries == EMPTY else max(1, (entries.bit_length()+6)//7)


@dataclass
class Cursor(Register):
    ordered: bool = False
    cache: int = 0

    def activate(self, axis):
        if self.ordered:
            return
        axis.fees["headers"] += 1
        self.ordered = True
        self.cache = self.seen if axis.dense else EMPTY
        if self.seen | self.flags:
            self.convert(axis)
            axis.fees["conversion_writes"] += axis.width//4

    def get(self, axis, pos):
        entries = self.cache & ENTRIES
        count = length(entries)
        require(pos <= count and pos < 8, "ordinal gap")
        axis.fees["cache_lookups"] += 1
        if pos < count:
            i = entries >> (7*pos) & 127
            return i, axis.inverse[i]
        for i in range(self.cache >> 56, len(axis.keys)):
            rank = axis.inverse[i]
            if not self.seen >> rank & 1:
                prior = entries if count else 0
                self.cache = ((i+1) << 56) | prior | (i << (7*pos))
                axis.fees["appends"] += 1
                axis.fees["cache_peak"] = max(axis.fees["cache_peak"], pos+1)
                return i, rank
            axis.fees["cold_index_reads"] += 1
        raise ValueError("nonempty unseen suffix missing")

    def remove(self, axis, index):
        if axis.dense:
            self.cache |= 1 << index
            return
        entries = self.cache & ENTRIES
        size = length(entries)
        if not size:
            return
        axis.fees["word_tests"] += 1
        ix = find_field(entries, index)
        if ix < 0 or ix >= size:
            return
        below = low(7*ix)
        new = (entries & below) | ((entries >> 7) & ~below)
        self.cache = self.cache & ~ENTRIES | (new if size > 1 else EMPTY)
        axis.fees["deletes"] += 1


class Backup(Scan):
    """Remember just the original seen word during a lookup interrupted by conversion."""

    def __init__(self, axis, cursor):
        super().__init__(axis, cursor)
        self.interrupted = None
        self.tried = 0

    def position(self):
        a = self.axis
        if not a.ready:
            return super().position()
        if self.interrupted is None and not a.dense:
            i, rank = self.cursor.get(a, self.tried)
            self.tried += 1
        else:
            mask = self.cursor.cache if self.interrupted is None else self.interrupted
            unseen = a.full & ~(mask | low(self.at))
            i = (unseen & -unseen).bit_length()-1
            self.at = i+1
            a.fees["post_extract"] += 1
            rank = a.inverse[i]
        a.fees["scan_index_reads"] += 1
        a.last_position = i
        return i, rank


class Lazy(Race):
    """A migration bit per root. The encounter buffer uses at most a second machine word."""

    paced = False
    queue_above = 64

    def __init__(self, keys, cap=9, sliced=False):
        require(not sliced, "unsupported scan")
        order = Builder if self.paced else Order
        super().__init__(keys, cap, order=order)
        self.axis.dense = len(keys) <= self.queue_above
        self.axis.width = next(w for w in (16, 32, 64, 128) if len(keys) <= w)

    def open(self, root):
        require(root not in self.cursors, "already open")
        self.cursors[root] = Cursor(ordered=self.axis.ready, cache=0 if self.axis.dense else EMPTY)

    def sorted_state(self, clock):
        return clock.ordered

    def begin(self, clock):
        if self.axis.ready:
            clock.activate(self.axis)
        return Backup(self.axis, clock)

    def activate(self, scan):
        clock = scan.cursor
        scan.interrupted = clock.seen
        # Exclusions already translated with the permanent state need no second read.
        scan.old &= ~(clock.seen | clock.flags)
        clock.activate(self.axis)

    def emit(self, root, literal, leader=True):
        clock = self.cursors[root]
        old = clock.seen.bit_count()
        before = self.fees["register_reads"] + self.fees["pending_reads"]
        super().emit(root, literal, leader)
        if clock.ordered and clock.seen.bit_count() > old:
            clock.remove(self.axis, self.axis.last_position)
        now = self.fees["register_reads"] + self.fees["pending_reads"]
        self.fees["burst"] = max(self.fees["burst"], now-before)


class Paced(Lazy):
    paced = True

    def reserve(self, ordered_hit):
        return int(ordered_hit and not self.axis.dense)
