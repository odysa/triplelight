"""Localize primary call credit to per-key donor price envelopes and endpoint decisions."""
from array import array
from collections import Counter
from itertools import product
from typing import NamedTuple

from run_pressure import LONGEST, TRANSITIONS, thresholds
from run_price import INDEPENDENT, maximize
from stream_certificate import require
from sweep_keys import active, reductions


CALLS = (64, 256)
SLOPES = (1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 15, 16, 18, 19, 20, 22, 23, 24)
SUPPORT = tuple((c, a, b) for c in CALLS for a, b in (INDEPENDENT[c], *((t, 1) for t in SLOPES)))
TARGETS = tuple((c, a, b) for c, a, b in SUPPORT if b != 1 or a in (16, 20, 24))


class Endpoint(NamedTuple):
    rank: int
    saving: int
    reward: int

    def loss(self, use):
        return max(0, self.reward)-use*self.reward


def endpoint(words, index, c, a, b):
    word = words[index]
    d = word >> 45 & 16383
    repeats = word >> 36 & 255
    if d and repeats:
        s = (word >> 23 & 8191)-22
        v = d+c-s
        return Endpoint(index, s, 2*(b*s-a*max(v, (1+repeats)*v)))
    return None


class Credit:
    """Loss bounds from private supports at lower slopes, for each requested number of cuts."""
    def __init__(self, rows, arm, trial, available, costs):
        c, a, b = trial
        self.fee = 2*a*c
        self.available = available
        self.costs = costs
        base = rows[trial][arm]
        self.lines = [(a*values[arm]-p*base, 2*(a*q-p*b), p)
                      for (call, p, q), values in rows.items() if call == c and a*q >= p*b]

    def most(self, free, kind=1):
        best = 0
        for count, pressure in enumerate(self.costs[1:], start=1):
            need = max(0, pressure[kind]-free)
            if need > self.available:
                break
            delta = min((y-m*need)//p for y, m, p in self.lines)
            best = max(best, self.fee*count+delta)
        return best


class Chain:
    """A mixed endpoint may affect two cuts. Charge its deviation from the uncoupled price once."""
    def __init__(self):
        self.primary = self.volume = self.overflow = 0
        self.keys = self.active = self.joins = 0
        self.total = {0: 0}
        self.last = None

    def append(self, left, right, credit):
        shared = left is not None and self.last == left
        self.joins += int(shared)
        self.keys += 1
        self.primary += (len(credit.costs)-1)*credit.fee
        first = left.saving if left else 0
        last = right.saving if right else 0
        self.volume += credit.most(first+last, 0)
        gift = credit.most(first+last)
        self.active += int(gift > 0)
        self.overflow += gift
        result = {}
        for x, y in product(range(2 if left else 1), range(2 if right else 1)):
            before = self.total[x] if shared else max(self.total.values())
            if left and not shared:
                before -= left.loss(x)
            if right:
                before -= right.loss(y)
            savings = x*first + y*last
            granted = gift if savings == first+last else credit.most(savings)
            score = before+granted
            if y not in result or score > result[y]:
                result[y] = score
        self.total, self.last = result, right

    def report(self):
        linked = max(self.total.values())
        require(0 <= linked <= self.overflow <= self.volume <= self.primary, "credit order")
        return [self.primary, self.volume, self.overflow, linked, self.keys, self.active, self.joins]


def profiles(words, caps, stats):
    """Share support calculations across caps and reuse geometrically identical pressure rows."""
    intervals = {}
    chosen = bytearray(bool(w >> 45 & 16383) for w in words)
    for cap in caps:
        keys = active(words, cap)
        cuts = reductions(words, chosen, keys, cap)
        for key in keys:
            lo, hi = key.start, key.end
            start = words[lo]
            d = start >> 45 & 16383
            s = (start >> 23 & 8191)-22
            for c in CALLS:
                clip = int(bool(key.clipped and (not d or d+c <= s)))
                save = cuts[lo, hi][clip]
                if save:
                    spec = (cap, lo+clip, key.full if clip else key.calls, save)
                    cases = intervals.setdefault((lo, hi), {})
                    cases.setdefault(spec, []).append(c)
    for (lo, hi), cases in sorted(intervals.items()):
        require(hi-lo <= LONGEST, "primary key length")
        stats["keys"] += 1
        stats["longest"] = max(stats["longest"], hi-lo)
        for (_, start, _, save) in cases:
            stats["cells"] += (hi-start)*save
            require(stats["cells"] <= TRANSITIONS, "primary work cap")
        yield lo, hi, cases


def audit(words, rows, caps):
    require(len(words) == (rows+255)//256, "mismatched final rank")
    states = {(cap, trial, arm): Chain()
              for cap, trial, arm in product(caps, TARGETS, range(3))}
    stats = Counter()
    last = 0
    for lo, hi, cases in profiles(words, caps, stats):
        start = lo+int(bool(words[lo] >> 36 & 255))
        end = hi-int(bool(words[hi-1] >> 36 & 255))
        require(last <= start < end and all(not (w >> 36 & 255) for w in words[start:end]),
                "invalid private component")
        last = end
        stats["private"] += end-start
        n = min(rows, 256*end)-256*start
        local = maximize(words[start:end], n, SUPPORT)
        available = local["stats"].get("displacement", 0)
        values = {(c, a, b): parts for c, a, b, *parts in local["scores"]}
        for (cap, initial, count, saving), calls in cases.items():
            widths = array("I", (words[i] >> 23 & 8191 for i in range(initial, hi)))
            costs = thresholds(widths, cap, count, saving)
            stats["profiles"] += 1
            stats["tests"] += saving
            stats["stricter"] += sum(y > x for x, y in costs)
            stats["extra"] += sum(y-x for x, y in costs)
            for trial in TARGETS:
                if trial[0] not in calls:
                    continue
                left = endpoint(words, initial, *trial)
                right = endpoint(words, hi-1, *trial)
                require(not left or not right or left.rank < right.rank, "repeated endpoint")
                for arm in range(3):
                    invoice = Credit(values, arm, trial, available, costs)
                    states[cap, trial, arm].append(left, right, invoice)
    additions = [[cap, *trial, arm, *state.report()]
                 for (cap, trial, arm), state in states.items()]
    return dict(stats=stats, additions=additions)


def bounds(report, prior):
    """Intersect each tier with the prior full allowance and all target tangents."""
    result = {str(row["cap"]):
              {str(c): [[bound]*4 for bound, _ in row["upper"][str(c)]] for c in CALLS}
              for row in prior["caps"]}
    values = {(c, a, b): parts for c, a, b, *parts in prior["scores"]}
    for cap, c, a, b, arm, *rest in report["additions"]:
        cuts = result[str(cap)][str(c)][arm]
        for t, extra in enumerate(rest[:4]):
            cuts[t] = min(cuts[t], (values[c, a, b][arm]+extra)//(2*b))
    return result
