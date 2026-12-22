"""Align contiguous reads to two destination cuts using at most six scalar grouping counts."""
from bisect import bisect_left, bisect_right
from typing import NamedTuple

from audit_pack import require,uint


class Counts(NamedTuple):
    left: int
    middle: int
    right: int
    start: int
    end: int
    total: int

    @property
    def scalar(self):
        return self.left+self.middle+self.right

    @property
    def align_left(self):
        return self.left+self.end

    @property
    def align_right(self):
        return self.start+self.right

    def validate(self):
        require(all(uint(n) for n in self) and self.middle > 0 and self.total > 0, "invalid calls")
        for joined,first,last in ((self.start,self.left,self.middle),(self.end,self.middle,self.right),
                                 (self.total,self.left,self.end),(self.total,self.start,self.right)):
            require(max(first,last) <= joined <= first+last <= joined+1, "violated cut inequality")


class Decision(NamedTuple):
    align: str
    calls: int
    descriptors: int


def select(q, budget):
    """Fewest descriptors at this budget, then fewest calls."""
    q.validate()
    require(uint(budget,q.total), "insufficient call budget")
    if q.scalar <= budget:
        return Decision("both",q.scalar,0)
    if min(q.align_left,q.align_right) <= budget:
        if q.align_left <= q.align_right:
            return Decision("left",q.align_left,2)
        return Decision("right",q.align_right,2)
    middle_groups = q.total+2-q.left-q.right
    require(budget == q.total and middle_groups >= q.middle, "invalid shared boundary count")
    return Decision("none",q.total,3 if middle_groups == 1 else 4)


def partition(axis,span,cap,reverse=False):
    a,b = span
    while a < b:
        if reverse:
            prev = bisect_left(axis,axis[b]-cap,a,b)
            require(prev < b, "reverse frame above cap")
            yield prev,b
            b = prev
        else:
            after = bisect_right(axis,axis[a]+cap,a+1,b+1)-1
            require(after > a, "forward frame above cap")
            yield a,after
            a = after


def counts(axis,window,cap,reverse=False):
    i,a,b,j = window
    require(0<=i<=a<b<=j<len(axis) and cap>0, "invalid ranges")
    parts = ((i,a),(a,b),(b,j),(i,b),(a,j),(i,j))
    return Counts(*(sum(1 for _ in partition(axis,p,cap,reverse)) for p in parts))


def organize(axis,window,cap,align):
    i,a,b,j = window
    cuts = {"none": (i,j),"left": (i,a,j),"right": (i,b,j),"both": (i,a,b,j)}[align]
    for l,r in zip(cuts,cuts[1:]):
        yield from partition(axis,(l,r),cap)


def invoice(groups,window):
    _,a,b,_ = window
    calls = descriptors = 0
    for left,right in groups:
        mixed = (left<a<right)+(left<b<right)
        calls += 1
        descriptors += mixed+bool(mixed)
    return calls,descriptors
