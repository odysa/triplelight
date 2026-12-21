"""Exact capped call cover from two streams of native subject fences."""
from collections import deque
from dataclasses import dataclass

from audit_pack import require
from paired_cover import Cover
from paired_delta import Decisions, Starts
from paired_route import CAP


class Window:
    """Rank-ordered active starts, with strictly increasing adjusted scores."""

    def __init__(self, cap, call, packed, frames):
        self.candidates = Starts(cap, call, frames) if packed else deque()
        self.rank = -1
        self.offered = self.expired = self.dropped = 0
        self.peak = self.bytes = 0

    def offer(self, frame, prefix, cap):
        candidates = self.candidates
        rank, start, end, _ = frame
        if self.rank != rank:
            require(self.rank < rank, "backwards native scan")
            self.rank = rank
            score = prefix - start
            while candidates and end - candidates[0][0] > cap:
                candidates.popleft()
                self.expired += 1
            while candidates and candidates[-1][2] >= score:
                candidates.pop()
                self.dropped += 1
            candidates.append((start, rank, score))
            self.offered += 1
            self.peak = max(self.peak, len(candidates))
            self.bytes = max(self.bytes, getattr(candidates, "used", 0))
        _, first, amount = candidates[0]
        return end + amount, first


def frames(column, cap):
    # Even intermediate frames without a common subject consume physical space.
    low = start = 0
    for i, (high, width) in enumerate(column):
        require(type(high) is int and high >= low and type(width) is int and 0 < width <= cap,
                "invalid native frame")
        yield i, start, start + width, high
        low = high
        start += width


def forward(columns, cap):
    a, b = (frames(c, cap) for c in columns)
    x, y = next(a, None), next(b, None)
    low = 0
    while x and y:
        end = min(x[3], y[3])
        if low < end:
            yield x, y
        if x[3] == end:
            x = next(a, None)
        if y[3] == end:
            y = next(b, None)
        low = end
    # Also validate trailing frames that have no coverage obligations.
    for tail in (a, b):
        for _ in tail:
            pass


def backward(columns):
    """Reverse the interval merge using lower fences. Equal endpoints include no empty cells."""
    a, b = columns
    x, y = len(a) - 1, len(b) - 1
    while x >= 0 and y >= 0:
        u = a[x - 1][0] if x else 0
        v = b[y - 1][0] if y else 0
        if max(u, v) < min(a[x][0], b[y][0]):
            yield x, y
        x -= u >= v
        y -= v >= u


def recover(columns, decisions):
    masks = tuple(bytearray(len(c)) for c in columns)
    boundaries = list(map(len, columns))
    active = None
    for edge in backward(columns):
        role, start = decisions.pop()
        if active is not None and edge[active] >= boundaries[active]:
            continue
        stop = edge[role] + 1
        require(0 <= start < stop <= boundaries[role], "overlapping or misordered traceback")
        for rank in range(start, stop):
            masks[role][rank] = 1
        active = role
        boundaries[role] = start
    require(decisions.bits == 0 and not any(decisions.latest), "unused call decisions")
    return masks


@dataclass(frozen=True)
class Result:
    score: int
    cover: Cover | None
    stats: dict


def solve(columns, call, cap=CAP, *, packed=True, trace=True, emit=None):
    """Price with two deques. Traceback and a streamed dual certificate are independent options."""
    require(type(call) is int and call >= 0 and type(cap) is int and cap > 0, "integer charges required")
    require(len(columns) == 2, "expected two orders")
    decisions = Decisions() if trace else None
    windows = [Window(cap, call, packed, len(c)) for c in columns]
    value = edges = 0
    for edge in forward(columns, cap):
        a, i = windows[0].offer(edge[0], value, cap)
        b, j = windows[1].offer(edge[1], value, cap)
        best = call + min(a, b)
        require(best >= value, "negative dual weight")
        if emit is not None:
            emit(best - value)
        if decisions is not None:
            decisions.push(int(a > b), i if a <= b else j)
        value = best
        edges += 1
    bits = decisions.bits if decisions is not None else 0
    total = sum(map(len, columns))
    stats = dict(edges=edges, bits=bits, frames=total, offered=sum(w.offered for w in windows),
                 expired=sum(w.expired for w in windows), dropped=sum(w.dropped for w in windows),
                 peak=max(w.peak for w in windows), gap_peak=max(w.bytes for w in windows),
                 reserved=sum(len(w.candidates.ring) for w in windows) if packed else 0)
    require(stats["peak"] <= min(cap, call + 1) and bits <= total + 2 * edges, "invalid size bound")
    cover = None
    if decisions is not None:
        cover = Cover(value, recover(columns, decisions))
    return Result(value, cover, stats)
