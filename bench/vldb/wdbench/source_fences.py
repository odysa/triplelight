"""Necessary width and reuse conditions for immutable POS postings from sparse last-key fences."""
from bisect import bisect_left
from dataclasses import dataclass

from audit_pack import require, uint
from paired_geometry import BLOCK


MIN_ROWS = 512
BATCH_WORDS = 1024
MASK_HEADER = 176
NET_POOL = 589824 - 776


def words(first, last):
    """Number of 64-ID words in a closed span, including both boundary words."""
    return max(0, (last >> 6) - (first >> 6) + 1)


@dataclass(frozen=True)
class Core:
    # Every enclosing scan must include [first, stop). Exclude even fully aligned
    # boundaries before charging mandatory encoded reads under TL_PACKED_BOUNDARY=edges.
    first: int
    stop: int
    rows: int

    @property
    def interior(self):
        return self.first + 1, max(self.first + 1, self.stop - 1)


@dataclass(frozen=True)
class Posting:
    rows: int
    first: int
    stop: int
    low: int
    high: int
    tails: tuple
    origin: int
    block: int

    @property
    def width(self):
        return words(self.low, self.high)

    @property
    def mask_floor(self):
        return MASK_HEADER + 8 * (self.width + (self.stop - self.first + 63) // 64)

    def enclosed(self, low, high):
        """Apply the same monotone partition as Prefix::enclose to the forced interval."""
        require(self.low <= low <= high <= self.high, "unproved owner interval")
        # A mixed trailing frame ends above this posting's key. A search
        # past the final matching tail selects that mixed frame.
        a = self.first + bisect_left(self.tails, low)
        b = self.first + bisect_left(self.tails, high) + 1
        require(self.first <= a < b <= self.stop, "invalid owner range")
        count = min(self.origin + self.rows, b * self.block) - max(self.origin, a * self.block)
        require(0 < count <= self.rows, "invalid enclosed cardinality")
        return Core(a, b, count)


def posting(key, bounds, fences, total, *, block=BLOCK, minimum=MIN_ROWS):
    """A complete fence inside a prefix constrains both ends by strict monotonicity."""
    b = bounds
    require(block > 0 and minimum >= block and uint(total), "invalid physical dimensions")
    frames = (total + block - 1) // block
    require(0 <= b.lo <= b.hi <= total and 0 <= b.first <= b.stop <= frames,
            "invalid rank interval")
    require((b.first == b.lo // block or b.lo == total and b.first == frames)
            and b.stop == min(b.hi // block + 1, frames), "inconsistent directory bounds")
    require(len(fences) == 3 * (b.stop - b.first + 1), "missing boundary fence")
    prev = tuple(fences[:3])
    require((prev[:2] < key if b.first else prev == (0, 0, 0)), "invalid predecessor")
    tails = []
    low = high = None
    for i in range(b.first, b.stop):
        at = 3 * (i - b.first + 1)
        row = tuple(fences[at:at+3])
        require(all(uint(x) for x in row) and (i == 0 or prev < row), "invalid directory order")
        prev = row
        rank = min((i + 1) * block, total) - 1
        if rank >= b.hi:
            require(row[:2] > key, "missing strict upper fence")
            continue
        require(row[:2] == key and rank >= b.lo, "missing matching fence")
        tail = row[2]
        # At least rank - lo identifiers precede this value in the posting.
        # Similarly hi - 1 - rank identifiers must follow it.
        a, z = tail - (rank - b.lo), tail + (b.hi - 1 - rank)
        require(uint(a) and uint(z) and (high is None or z >= high), "infeasible tail gaps")
        if low is None:
            low = a
        high = z
        tails.append(tail)
    count = b.hi - b.lo
    if count < minimum:
        return None
    require(low is not None and high - low >= count - 1, "missing endpoint witness")
    stop = (b.hi + block - 1) // block
    return Posting(count, b.first, stop, low, high, tuple(tails), b.lo, block)


def sources(postings):
    """Return all possible smallest sides of a skewed subset and their universal common interval."""
    n = max((p.rows for p in postings), default=0)
    candidates = [p for p in postings if 16 * p.rows < n]
    if not candidates:
        return [], None
    # A subset only relaxes the intersection. Use all potentially eligible
    # postings, including those which a particular query plan might omit.
    return candidates, (max(p.low for p in postings), min(p.high for p in postings))
