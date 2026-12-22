"""Skip forced pivots, then clamp the remaining test to the feasible live interval."""

from functools import lru_cache
from typing import NamedTuple

from . import role_selective_table as encoding
from .role_costs import require


class Result(NamedTuple):
    hit: int | None
    cut: int
    path: tuple
    equal: bool
    skipped: int
    clamped: int
    legacy: int
    codes: int
    roots: int
    nodes: int


class Hull:
    def __init__(self, payload):
        self.book = encoding.Table(payload, True) if payload else None
        self.query = lru_cache(maxsize=16384)(self._query)

    def _query(self, n, m, y, live):
        """Doubled y encodes every relative key and gap, including an inactive equality."""
        require(3 <= m <= n <= 128 and 0 <= y <= 2*m, "invalid spans")
        require(live & 1 and live.bit_length() == m and live.bit_count() >= 3, "wrong live hull")
        path = []
        skipped = clamped = legacy = nodes = 0
        codes = int(self.book is not None and encoding.model.possible(n, m))
        node = self.book.root(n, m) if self.book else None
        roots = int(node is not None)

        def stop(cut, i=None):
            hit = i if i is not None and live >> i & 1 else None
            return Result(hit, cut, tuple(path), i is not None, skipped, clamped, legacy,
                          codes, roots, nodes)

        if node is None:
            path.append(0)
            if y <= 1:
                return stop(y, 0 if y else None)
            path.append(m-1)
            if y >= 2*m-1:
                return stop(m, m-1 if y & 1 else None)
            low, high = 1, m-1
            base, end = 1+m-n, m-1
        else:
            low = base = 0
            high = end = m
        possible = live & ((1 << high)-(1 << low))
        while possible:
            require(base < end, "unfinished search")
            if roots:
                offset, left, right = self.book.pivot(end-base, node)
                i = base+offset
                nodes += 1
            else:
                i = (base+end)//2
                left = right = None
            if i < low or i >= high:
                skipped += 1
                legacy += int(not roots and i <= 0)
                smaller = i >= high
            else:
                first = (possible & -possible).bit_length()-1
                last = possible.bit_length()-1
                q = min(last, max(first, i))
                clamped += int(i != q)
                path.append(q)
                if y == 2*q+1:
                    return stop(q+1, q)
                smaller = y < 2*q+1
                if smaller:
                    high = q
                else:
                    low = q+1
                possible &= (1 << high)-(1 << low)
            if smaller:
                end, node = i, left
            else:
                base, node = i+1, right
        return stop(high)


def validate(hull, n, m, y, mask):
    result = hull.query(n, m, y, mask)
    goal = y//2 if y & 1 and mask >> (y//2) & 1 else None
    old = (y+1)//2
    require(result.hit == goal, "different positive rank")
    require(mask >> old << old == mask >> result.cut << result.cut,
            "different surviving active suffix")
    require(not result.equal or y & 1, "equality on an open gap")
    if y == 0 or y == 2*m:
        require(result.path[-1] in (0, m-1), "missing exterior witness")
    elif y in (1, 2*m-1):
        require(result.hit is not None, "missed endpoint")
    require(0 <= result.legacy <= result.skipped and
            result.clamped <= len(result.path), "impossible root charges")
    return result
