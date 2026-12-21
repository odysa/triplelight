"""Worst expected regret with a fixed cap and a single random phase."""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import accumulate, groupby, pairwise
from math import lcm


@dataclass(frozen=True)
class Game:
    """Each tuple entry is the number of incumbent labels in one group.

    If charged, words must be visited in order, finishing the mandatory
    labels of one word before advancing. Otherwise label order is free.
    """
    width: int
    counts: tuple
    s: int
    charged: bool

    def __post_init__(self):
        if (not self.counts or any(c < 0 or c >= self.width for c in self.counts)
                or self.s <= 0 or self.cap >= self.old_mandatory):
            raise ValueError("need forced mandatory exhaustion with a positive allowance")

    @property
    def q(self):
        return self.width*len(self.counts)-sum(self.counts)

    @property
    def old_mandatory(self):
        last = max((g for g, c in enumerate(self.counts, 1) if c), default=0)
        return sum(self.counts) + self.charged*last

    @property
    def cap(self):
        return self.q+self.s+self.charged*len(self.counts)

    def labels(self):
        """One-based word, incumbent cost b and unavoidable cost a before any selected ranks."""
        i = 0
        for g, n in enumerate(self.counts, 1):
            prior = self.charged*(g+(g-1)*self.width-i)
            for _ in range(n):
                i += 1
                yield g, i+self.charged*g, prior


def level(game):
    """Solve the affine equation on the prefix with positive demand."""
    labels = list(game.labels())
    cap = game.cap
    weights = []
    total = F()
    cost = F()
    for k, (_, b, a) in enumerate(labels, 1):
        weight = 1/(cap-a-F(game.s+1, 2))
        weights.append(weight)
        total += weight
        cost += weight*(cap-b)
        r = (cost-game.s)/total
        if k == len(labels) or cap-labels[k][1] <= r:
            if total > 1 or r < 0:
                raise ValueError("prefix dual needs a different normalization")
            inclusion = [w*(cap-b-r) for w, (_, b, _) in zip(weights, labels[:k], strict=True)]
            if not all(0 < x <= 1 for x in inclusion) or sum(inclusion) != game.s:
                raise ValueError("not a feasible probability profile")
            return r, weights, inclusion
    raise ValueError("no incumbent labels")


def dual(game, weights):
    """Exact best response to a fixed adversary on the first k incumbent labels.

    Non-target probes can only hurt against this distribution. For each
    number of selected targets, credit all unselected targets for finishing
    short of the cap. An exchange within one word puts larger weights first.
    """
    labels = list(game.labels())
    denominator = lcm(*(w.denominator for w in weights))
    integer = [int(w*denominator) for w in weights]
    if len(weights) > len(labels) or min(integer) <= 0:
        raise ValueError("adversary requires a nonempty positive prefix")
    prefix = labels[:len(weights)]
    choices = sorted(zip(prefix, integer, strict=True),
                     key=lambda item: (item[0][0] if game.charged else 0, -item[1]))
    total = sum(integer)
    best = 0
    for r in range(min(game.s, len(weights))+1):
        saving = game.s-r
        gain = [0]+[None]*r
        for i, ((_, _, a), w) in enumerate(choices, 1):
            for j in range(min(r, i), 0, -1):
                score = gain[j-1]+w*(game.cap-saving-a-j)
                if gain[j] is None or score > gain[j]:
                    gain[j] = score
        best = max(best, saving*total+gain[r])
    prior = sum(w*(game.cap-b) for w, (_, b, _) in zip(integer, prefix, strict=True))
    return F(prior-best, total)


def systematic(probabilities, *, start=0, reverse=False):
    """Enumerate exact masses of all phase intervals without drawing random values."""
    if not probabilities or not all(0 < p <= 1 for p in probabilities):
        raise ValueError("need positive inclusion probabilities bounded by one")
    size = lcm(*(p.denominator for p in probabilities))
    ends = list(accumulate(int(p*size) for p in probabilities))
    marks = sorted({0, size, *(e % size for e in ends)})
    for a, b in pairwise(marks):
        order = tuple(start+bisect_right(ends, x) for x in range(a, ends[-1], size))
        mass = F(b-a, size*(1+reverse))
        yield mass, order
        if reverse:
            yield mass, order[::-1]


def pure_word(game, inclusion):
    """Try an exact distribution supported on one group of incumbent probes per draw."""
    partial = []
    for _, ids in groupby(enumerate(game.labels()), key=lambda x: x[1][0]):
        indexes = [i for i, _ in ids if i < len(inclusion)]
        if not indexes:
            break
        p = [inclusion[i] for i in indexes]
        mass = sum(p)/game.s
        if max(p) > mass:
            return None
        for w, order in systematic([v/mass for v in p], start=indexes[0], reverse=True):
            partial.append((w*mass, order))
    return partial


def schedule(game, scale, target):
    """Allocate phase cells from left to right at their actual inspection rank."""
    position = 0
    inclusion = []
    for _, b, a in game.labels():
        needed = scale*(game.cap-b)-target
        if needed <= 0:
            break
        begin = position
        while needed > 0:
            rank = position//scale+1
            if rank > game.s:
                return None
            saving = game.cap-a-rank
            take = min((needed+saving-1)//saving, rank*scale-position)
            position += take
            needed -= saving*take
            if position-begin > scale:
                return None
        inclusion.append(F(position-begin, scale))
    return inclusion


def grid(game, bound, bits=16):
    """Find a feasible target at fixed phase precision. No claim of optimality."""
    scale = 1 << bits
    lo = int(bound*scale)
    hi = (game.cap-2)*scale
    while lo < hi:
        mid = (lo+hi)//2
        if schedule(game, scale, mid) is None:
            lo = mid+1
        else:
            hi = mid
    inclusion = schedule(game, scale, hi)
    if not inclusion:
        raise ValueError("no nonempty policy found")
    return F(hi, scale), inclusion


def review(game, distribution):
    """Evaluate every selected outcome, cap and unselected cost in integer arithmetic."""
    labels = list(game.labels())
    law = list(distribution)
    denominator = lcm(*(mass.denominator for mass, _ in law))
    if not law or sum(mass for mass, _ in law) != 1:
        raise ValueError("incomplete distribution")
    base = realized = 0
    savings = [0]*len(labels)
    for mass, ids in law:
        if (mass <= 0 or len(ids) > game.s or len(ids) != len(set(ids))
                or any(i < 0 or i >= len(labels) for i in ids)):
            raise ValueError("bad mass, repeated probe or allowance violation")
        weight = int(mass*denominator)
        completion = game.cap-game.s+len(ids)
        if completion >= game.old_mandatory:
            raise ValueError("mandatory placements no longer harmless")
        base += weight*completion
        groups = [labels[i][0] for i in ids]
        if game.charged and groups != sorted(groups):
            raise ValueError("would require a word reload")
        for j, i in enumerate(ids, 1):
            _, b, a = labels[i]
            if a+j >= completion:
                raise ValueError("missing final mandatory probe")
            realized = max(realized, a+j-b)
            savings[i] += weight*(completion-a-j)
        selected = set(ids)
        first = next(i for i in range(len(labels)) if i not in selected)
        realized = max(realized, completion-labels[first][1])
    costs = [F(base-x, denominator)-b for x, (_, b, _) in zip(savings, labels, strict=True)]
    if max(costs) < 0:
        raise ValueError("need the negative-placement objective too")
    return max(costs), realized, len(law)
