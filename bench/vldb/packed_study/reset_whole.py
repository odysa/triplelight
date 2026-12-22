"""A common adversarial reset and a reduced-loss multiplicity bound for integral storage."""
from collections import Counter
from dataclasses import dataclass
from itertools import repeat

from frame_transfer import CAP
from reset_dual import Dual, separated
from reset_integer import TYPES, items, solve
from stream_certificate import require
from sweep_keys import reductions


def reset(word, call):
    donor = word >> 45 & 16383
    return donor > 0 and donor+call+22 > (word >> 23 & 8191)


@dataclass(frozen=True)
class Common:
    """Compile a fixed schedule to the pair of maximum-cost sweep oracles."""
    price: Dual
    g: int

    @property
    def a(self):
        return self.price.a+self.g

    @property
    def call(self):
        return self.price.call

    def options(self, word):
        # A contact can only change the price by one call in either direction.
        # At +/- one call the hinge in the mixed transition therefore becomes affine.
        step = self.a*self.call
        extra = word >> 36 & 255
        offset = step if reset(word, self.call) else -step
        adjustment = offset+extra*max(0, offset)
        out = []
        for width, v, reward, bit in self.price.options(word):
            weight = v+extra*max(v, 0)
            out.append((width, offset, adjustment-weight+reward, bit))
        return out


def observe(words, mask, keys, call, cap=CAP):
    """Direct recount, independent of both oracle transitions."""
    saved = weight = 0
    for i, word in enumerate(words):
        if mask[i]:
            size = (word >> 23 & 8191)-22
            v = (word >> 45 & 16383)+call-size
            saved += size
            weight += v+(word >> 36 & 255)*max(v, 0)
    cuts = reductions(words, mask, keys, cap)
    calls = sum(cold if reset(words[lo], call) else carry
                for (lo, _), (cold, carry) in cuts.items())
    return dict(saved=saved, weight=weight, calls=calls)


class Residual:
    """A sparse rank stream for the free copies. Keep original positions for replay."""
    def __init__(self, words, price, free):
        self.words = words
        self.price = price
        self.free = free

    def __iter__(self):
        at = 0
        left = self.free.copy()
        for i, w, s in items(self.words, self.price.call):
            if left.get((w, s), 0):
                left[w, s] -= 1
                yield from repeat(0, i-at)
                yield self.words[i]
                at = i+1
        require(not any(left.values()), "free ranks changed")

    def finish(self, mask):
        left = self.free.copy()
        for i, w, s in items(self.words, self.price.call):
            if left.get((w, s), 0):
                left[w, s] -= 1
            else:
                mask[i] = self.price.b*s > self.price.a*w
        require(not any(left.values()), "unmatched copies")


def tighten(words, mask, price, seed, credit, target):
    """All departures of one type jointly spend at most the available dual margin."""
    both, baseline = separated(words, price)
    a, b = price.a, price.b
    allowance = b*seed+a*credit+baseline-both
    margin = allowance-b*(target+1)
    if margin < 0:
        return solve(words, mask, price, seed, credit, target)
    counts = Counter()
    reward = spent = 0
    for _, w, s in items(words, price.call):
        value = b*s-a*w
        if value > margin:
            reward += s
            spent += w
        elif value >= -margin:
            counts[w, s] += 1
            if len(counts) > TYPES:
                return dict(status="type_limit", seed=seed, credit=credit, incumbent=target,
                            allowance=allowance, margin=margin, upper=allowance//b, types=len(counts))
    before = sum(counts.values())
    keep = drop = 0
    for (w, s), n in counts.items():
        reduced = b*s-a*w
        movable = n if not reduced else min(n, margin//abs(reduced))
        counts[w, s] = movable
        if reduced > 0:
            reward += (n-movable)*s
            spent += (n-movable)*w
            keep += n-movable
        else:
            drop += n-movable
    ranks = Residual(words, price, counts)
    trial = solve(ranks, mask, price, seed+reward, credit-spent, target)
    require(trial["allowance"] == allowance and trial["margin"] == margin
            and trial["items"]+keep+drop == before and trial["types"] == len(counts)
            and trial["fixed"] == seed+reward and trial["capacity"] == credit-spent,
            "reduced loss identity changed")
    trial.update(seed=seed, credit=credit, before=before, kept=keep, dropped=drop)
    if trial["status"] == "solved":
        ranks.finish(mask)
    return trial
