"""Functional replay of the native control stream in frames.rs."""
from hashlib import sha256
from struct import pack


class FrameOrder:
    def __init__(self):
        self._order = sha256()

    def demand(self, s, t):
        self._order.update(pack("<BQQ", 0, s, t))

    def event(self, side, done, tick, k, v):
        self._order.update(pack("<BBBQQQ", 1, side, done, tick, k, v or 0))

    def verdict(self, yes, tag):
        self._order.update(bytes((2, yes, len(tag))) + tag)

    def hexdigest(self):
        return self._order.hexdigest()


def reconstruct(events, prefix, visits, decisions):
    """Match opening and residual rounds, preserving cached or redeemed verdicts."""
    order = FrameOrder()

    def step(item):
        tick, _, _, role, _, k, v, done = item
        order.event("fr".index(role), done, tick, k, v)

    for item in events[:prefix]:
        step(item)
    i = prefix
    for pair, (tick, s, t, label, yes) in zip(visits, decisions, strict=True):
        if tuple(pair) != (s, t):
            raise ArithmeticError("demand and verdict disagree")
        order.demand(s, t)
        while i < len(events) and events[i][0] <= tick:
            if tuple(events[i][1:3]) != (s, t):
                raise ArithmeticError("event on a different demand")
            step(events[i])
            i += 1
        order.verdict(yes, label.encode("ascii"))
    if i != len(events):
        raise ArithmeticError("unpaired events at completion")
    return order.hexdigest()
