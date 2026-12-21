"""Bounded, double-ended gap storage and a backwards-readable index of chosen calls."""
from audit_pack import require


def spacing(limit, gaps):
    """Exact maximum varint bytes across at most gaps positive integers summing to at most limit."""
    require(0 <= gaps <= limit, "invalid aggregate gap limit")
    if gaps == 0:
        return 0
    size, remaining, step = gaps, limit - gaps, 127
    while remaining >= step:
        extra = min(gaps, remaining // step)
        size += extra
        remaining -= extra * step
        step *= 128
    return size


class Starts:
    """Only the two endpoint triples are explicit. Store their positive interior differences."""

    def __init__(self, cap, call, frames):
        gaps = min(cap - 1, call, max(0, frames - 1))
        self.ring = bytearray(2 * spacing(cap - 1, gaps) + spacing(call, gaps))
        self.begin = self.used = self.count = 0
        self.head = self.tail = None

    def _write(self, value):
        require(value > 0, "nonpositive queue gap")
        while True:
            require(self.used < len(self.ring), "queue difference bound exceeded")
            slot = (self.begin + self.used) % len(self.ring)
            self.used += 1
            if value < 128:
                self.ring[slot] = value | 128
                return
            self.ring[slot] = value & 127
            value >>= 7

    def _front(self):
        value = shift = 0
        while True:
            require(self.used > 0, "missing forward difference")
            byte = self.ring[self.begin]
            self.begin = (self.begin + 1) % len(self.ring)
            self.used -= 1
            value |= (byte & 127) << shift
            if byte & 128:
                return value
            shift += 7

    def _back(self):
        require(self.used > 0, "missing reverse difference")
        self.used -= 1
        last = self.ring[(self.begin + self.used) % len(self.ring)]
        require(last & 128, "missing difference terminator")
        value = last & 127
        while self.used:
            byte = self.ring[(self.begin + self.used - 1) % len(self.ring)]
            if byte & 128:
                break
            value = (value << 7) | byte
            self.used -= 1
        return value

    def append(self, item):
        if self.count:
            for x, y in zip(item, self.tail, strict=True):
                self._write(x - y)
        else:
            self.head = item
        self.tail = item
        self.count += 1

    def popleft(self):
        require(self.count > 0, "empty queue")
        self.count -= 1
        if self.count:
            self.head = tuple(x + self._front() for x in self.head)
        else:
            self.head = self.tail = None

    def pop(self):
        require(self.count > 0, "empty queue")
        self.count -= 1
        if self.count:
            a, b, c = self.tail
            score, rank, offset = self._back(), self._back(), self._back()
            self.tail = a - offset, b - rank, c - score
        else:
            self.head = self.tail = None

    def __getitem__(self, index):
        require(self.count and index in (0, -1), "expected queue endpoint")
        return self.head if index == 0 else self.tail

    def __len__(self):
        return self.count


class Decisions:
    """One delimiter, a unary increment of the start rank and a role bit per event."""

    def __init__(self):
        self.data = bytearray()
        self.bits = 0
        self.latest = [0, 0]

    def _mark(self):
        self.data[self.bits >> 3] |= 1 << (self.bits & 7)

    def _pop(self):
        require(self.bits > 0, "incomplete cover decisions")
        self.bits -= 1
        return (self.data[self.bits >> 3] >> (self.bits & 7)) & 1

    def push(self, role, start):
        delta = start - self.latest[role]
        require(delta >= 0, "decreasing winning call start")
        self.latest[role] = start
        size = (self.bits + delta + 2 + 7) // 8
        if len(self.data) < size:
            self.data.extend(bytes(size - len(self.data)))
        self._mark()
        self.bits += delta + 1
        if role:
            self._mark()
        self.bits += 1

    def pop(self):
        role = self._pop()
        start = self.latest[role]
        while not self._pop():
            self.latest[role] -= 1
        require(self.latest[role] >= 0, "invalid call start")
        return role, start
