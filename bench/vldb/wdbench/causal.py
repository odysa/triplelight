"""One-slot admission and retention using current-request directory information only."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import NamedTuple

from audit_pack import require
from frame_cache import overlap
from source_budget import calls
from source_fences import MASK_HEADER


IDLE = 16
MAX = (1 << 64)-1


class Policy(NamedTuple):
    ceiling: int
    width: str
    replacement: str
    calls: str
    copies: str


@dataclass(slots=True)
class Slot:
    owner: int
    span: tuple
    payload: int
    score: int


class Step(NamedTuple):
    action: str
    prior: int
    overlap: int
    carrying: int
    hit: int
    tested: int
    offer: int
    fill: int
    reuse: int
    held: int
    reads: int
    saved: int
    copied: int
    bank: int
    stock: int
    score: int


class Directory:
    """Read-only view restricted to the current prefix's own descriptor range."""
    __slots__ = ("_axis", "_first", "_end")

    def __init__(self, axis, span):
        self._axis = axis
        self._first, self._end = span

    def __getitem__(self, index):
        require(self._first <= index <= self._end, "unrelated frame lookup")
        return self._axis[index]

    def __len__(self):
        return self._end+1


class Demand:
    __slots__ = ("axis", "request", "lower", "upper")

    def __init__(self, axis, request):
        self.axis = Directory(axis, request.plan.outer)
        self.request = request
        self.lower = self.floor(IDLE)
        self.upper = self.price(IDLE)
        require(self.lower <= self.upper, "inverted demand")

    def floor(self, grant):
        event = self.request.hit(grant, False, False)
        return calls(self.axis, event.demand, event.cap)

    def price(self, grant, clip=None):
        hit = self.request.hit(grant, False, True)
        if clip is None:
            return calls(self.axis, hit.demand, hit.cap)
        first, last = hit.demand
        return (calls(self.axis, (first, min(last, clip[0])), hit.cap)
                + calls(self.axis, (max(first, clip[1]), last), hit.cap))

    def resident(self, slot):
        if slot is None:
            return 0, 0, 0
        charge = MASK_HEADER + slot.payload
        amount = 0
        if slot.owner == self.request.plan.origin:
            amount = overlap(self.axis, slot.span, self.request.core)
        return amount, self.price(charge), self.price(charge, slot.span) if amount else 0

    def spans(self, limit, whole):
        """Merge two descending width streams. No list of candidates is materialized."""
        axis = self.axis
        a, b = self.request.core
        if whole:
            length = axis[b]-axis[a]
            if 0 < length <= limit:
                yield length, (a, b)
            return
        i = bisect_right(axis, axis[a]+limit, a+1, b+1)-1
        j = bisect_left(axis, axis[b]-limit, a+1, b)
        while i > a or j < b:
            left = axis[i]-axis[a] if i > a else 0
            right = axis[b]-axis[j] if j < b else 0
            if left >= right:
                yield left, (a, i)
                i -= 1
            else:
                yield right, (j, b)
                j += 1

    def offer(self, capacity, budget, policy):
        best = None
        tested = 0
        for width, span in self.spans(capacity, policy.width == "whole"):
            if best is not None and best[0] > width:
                break
            tested += 1
            charge = width + MASK_HEADER
            fill = self.price(charge)
            if fill > self.lower+budget:
                continue
            remaining = min(MAX, budget+self.lower-fill) if policy.calls == "bank" else 0
            repeat = self.price(charge, span)
            if repeat > self.lower+remaining:
                continue
            candidate = width, -(fill+repeat), -span[0], span, fill, repeat
            if best is None or candidate > best:
                best = candidate
        return (tested, best[0], *best[3:]) if best else (tested, 0, None, 0, 0)


class Controller:
    """Two counters persist without a slot. No frequency table or request history."""
    __slots__ = ("policy", "slot", "bank", "stock")

    def __init__(self, policy):
        require(MASK_HEADER < policy.ceiling <= MAX, "insufficient slot")
        self.policy = policy
        self.slot = None
        self.bank = 0
        self.stock = policy.ceiling-MASK_HEADER

    def keep(self, amount):
        if self.slot is None:
            return False
        if not amount or self.policy.replacement == "stay":
            return True
        if self.policy.replacement == "large":
            return self.slot.payload >= amount
        if self.policy.replacement == "rent" and self.slot.score >= amount:
            self.slot.score -= amount
            return True
        return False

    def step(self, request):
        policy = self.policy
        maximum = policy.ceiling-MASK_HEADER
        budget = self.bank if policy.calls == "bank" else 0
        prior = self.slot.payload if self.slot else 0
        visible, carry, hit = request.resident(self.slot)
        tested = offer = fill = reuse = saved = copied = 0
        if visible and hit <= request.lower+budget:
            action, price, saved = "hit", hit, visible
            self.slot.score = min(maximum, self.slot.score+saved)
        else:
            tested, offer, span, fill, reuse = request.offer(self.stock, budget, policy)
            if self.slot is not None and carry <= request.lower and self.keep(offer):
                action, price = "hold", carry
            else:
                self.slot = None
                if span is not None:
                    self.slot = Slot(request.request.plan.origin, span, offer, offer)
                    action, price, copied = "fill", fill, offer
                else:
                    action, price = "idle", request.upper

        # The idle route executes the same reference. Its signed change is zero
        # even if rank information alone cannot identify the exact number of calls.
        if action != "idle":
            self.bank = min(MAX, self.bank+request.lower-price)
        if policy.copies == "bounded":
            self.stock = min(maximum, self.stock+saved-copied)
        require(self.bank >= 0 and self.stock >= 0, "prefix deficit")
        held = self.slot.payload+MASK_HEADER if self.slot else IDLE
        return Step(action, prior, visible, carry, hit, tested, offer, fill, reuse, held, price,
                    saved, copied, self.bank, self.stock, self.slot.score if self.slot else 0)
