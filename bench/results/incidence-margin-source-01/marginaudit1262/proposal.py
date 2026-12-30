"""The four candidate families under test. This file does not enumerate completions."""
from collections import Counter
from dataclasses import dataclass
from functools import cache


def slack(rows, cols):
    return tuple(sum(min(c,k) for c in cols)-sum(rows[:k]) for k in range(len(rows)+1))


def mask(indices):
    return sum(1 << i for i in indices)


@cache
def above(d, probes):
    """The upward closure of this one probe set as a bit vector."""
    universe = (1 << (1 << d)) - 1
    if not probes:
        return universe
    bit = probes & -probes
    period = (1 << (2*bit)) - 1
    selected = ((1 << bit)-1) << bit
    return above(d, probes ^ bit) & (universe // period * selected)


@cache
def covered(d, choices):
    exact = above(d,0)
    for options in choices:
        allowed = 0
        for p in options:
            allowed |= above(d,p)
        exact &= allowed
    return exact


@dataclass(frozen=True)
class Piece:
    offset: int
    left: tuple
    right: tuple
    rows: tuple
    cols: tuple
    rectangles: tuple
    strict: tuple

    def options(self, a, b, strict):
        candidates = set(self.strict if strict else self.rectangles)
        for labels, side, start in ((a,self.left,0),(b,self.right,self.offset)):
            for value in {labels[i] for i in side}:
                candidates.add(mask(start+i for i in side if labels[i]!=value))
        return tuple(sorted(candidates))

    def recover(self, a, b, p, reply):
        rc,cc = dict(zip(self.left,self.rows)),dict(zip(self.right,self.cols))
        counts = Counter()
        for i in self.left:
            for j in self.right:
                if reply[i] >> j & 1:
                    counts[a[i], b[j]] += 1
                    rc[i] -= 1
                    cc[j] -= 1
        unread_rows = [i for i in self.left if not (p >> i & 1)]
        unread_cols = [j for j in self.right if not (p >> (self.offset+j) & 1)]
        if not unread_rows or not unread_cols:
            if any(rc.values()) or any(cc.values()):
                raise AssertionError('unobserved cell with an empty axis')
        elif len({a[i] for i in unread_rows}) == 1:
            for j in unread_cols:
                counts[a[unread_rows[0]],b[j]] += cc[j]
        elif len({b[j] for j in unread_cols}) == 1:
            for i in unread_rows:
                counts[a[i],b[unread_cols[0]]] += rc[i]
        else:
            # Reverse ties to avoid accidentally relying on the input ordering.
            order = sorted(unread_cols,key=lambda j:(cc[j],j),reverse=True)
            for i in unread_rows:
                for j in order[:rc[i]]:
                    counts[a[i],b[j]] += 1
                    cc[j] -= 1
            if any(cc.values()):
                raise AssertionError('residual prefix reconstruction')
        return counts


class Planner:
    def __init__(self, rows, cols):
        m = len(rows)
        self.height = m
        self.pieces = []
        self.fixed = []
        zeros = [i for i,g in enumerate(slack(rows,cols)) if not g]
        for s,t in zip(zeros,zeros[1:]):
            left = tuple(range(s,t))
            right = tuple(j for j,d in enumerate(cols) if s<d<t)
            full = tuple(j for j,d in enumerate(cols) if d>=t)
            self.fixed.extend((i,j) for i in left for j in full)
            if not right:
                continue
            r = tuple(rows[i]-len(full) for i in left)
            c = tuple(cols[j]-s for j in right)
            rectangles, strict = [], []
            for k,g in enumerate(slack(r,c)):
                if g != 1:
                    continue
                if k <= len(r)-2:
                    take = mask(i for i,d in zip(left,r) if d>r[k])
                    take |= mask(m+j for j,d in zip(right,c) if d>k)
                    rectangles.append(take)
                    if r[k-1] > r[k]:
                        strict.append(take)
                if k >= 2:
                    take = mask(i for i,d in zip(left,r) if d<r[k-1])
                    take |= mask(m+j for j,d in zip(right,c) if d<k)
                    rectangles.append(take)
                    if r[k-1] > r[k]:
                        strict.append(take)
            self.pieces.append(Piece(m,left,right,r,c,tuple(rectangles),tuple(strict)))

    def choices(self, a, b, strict=False):
        return tuple(part.options(a,b,strict) for part in self.pieces)

    def recover(self, a, b, p, matrix):
        reply = tuple(r if p >> i & 1 else r & (p >> self.height)
                      for i,r in enumerate(matrix))
        counts = Counter((a[i],b[j]) for i,j in self.fixed)
        for part in self.pieces:
            counts.update(part.recover(a,b,p,reply))
        return counts
