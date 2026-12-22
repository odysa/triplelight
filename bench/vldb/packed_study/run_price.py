"""All-reset storage ceilings from a compressed donor-width journal."""
from collections import Counter
from functools import lru_cache

from run_calls import Lattice, LIMIT, RANKS, possible
from stream_certificate import require
from sweep_keys import active, reductions


INDEPENDENT = {0: (161, 93), 64: (485, 86), 256: (869, 278)}
PRICES = (1, 2, 4, 6, 8, 10, 12, 16, 20, 24, 28, 32, 36, 40, 48, 56, 64, 96, 128)
TRIALS = tuple((c, a, b) for c, (p, q) in INDEPENDENT.items()
               for a, b in ((p, q), *((t, 1) for t in PRICES)))


def credit(words, cap, calls):
    """Grant every primary saving under the single reset pattern used to price donor work."""
    selected = bytearray(bool(w >> 45 & 16383) for w in words)
    keys = active(words, cap)
    savings = reductions(words, selected, keys, cap)
    fixed = {str(c): 0 for c in calls}
    for (lo, _), (cold, held) in savings.items():
        word = words[lo]
        donor = word >> 45 & 16383
        saving = (word >> 23 & 8191)-22
        for c in calls:
            fixed[str(c)] += cold if donor and donor+c > saving else held
    return dict(cap=cap, active=len(keys), fixed=fixed,
                ceiling=sum(max(pair) for pair in savings.values()))


class Frontier:
    """Price every suffix against a closed prefix or an unmatched carried boundary."""
    def __init__(self, trials, k, limit):
        self.k, self.limit = k, limit
        self.terms = tuple((2*(a+b), a, 2*a*c) for c, a, b in trials)
        self.fresh = [0]*len(trials)
        self.carry = [0]*len(trials)
        self.pending = None
        self.history = []
        self.stats = Counter()

    def cut(self):
        self.history.clear()
        self.pending = None

    def extend(self, saving, donor, ordinary):
        if len(self.history) == self.k:
            self.history.pop(0)
        self.history.append((saving, donor, self.fresh, self.carry, self.pending))
        fresh = [v+w for v, w in zip(self.fresh, ordinary, strict=True)]
        carry = [v+w for v, w in zip(self.carry, ordinary, strict=True)]
        opened = [None]*len(fresh)
        span = Lattice()
        saved = pair_sum = 0
        for s, d, before, closed, seam in reversed(self.history):
            if not span.prepend(d):
                self.stats["inconsistent"] += 1
                break
            saved += s
            pair_sum += d
            if span.carried > self.limit:
                self.stats["too_large"] += 1
                break
            fits_fresh = span.fresh <= self.limit
            self.stats["sizes"] += 1
            self.stats["fresh"] += int(fits_fresh)
            if not fits_fresh and seam is None:
                continue
            # Twice the donor union is the pair sum plus two outer unmatched donors.
            ends = 2*span.fresh-pair_sum
            left = span.lo
            right = ends-(span.hi if span.length % 2 else span.lo)
            for t, (factor, a, fee) in enumerate(self.terms):
                score = factor*saved-a*pair_sum-fee
                if fits_fresh:
                    whole = score-a*ends
                    if (v := before[t]+whole) > fresh[t]:
                        fresh[t] = v
                    if (v := closed[t]+whole) > carry[t]:
                        carry[t] = v
                    v = closed[t]+score-a*left
                    if opened[t] is None or v > opened[t]:
                        opened[t] = v
                if seam is not None:
                    v = seam[t]+score
                    if opened[t] is None or v > opened[t]:
                        opened[t] = v
                    end = v-a*right
                    if end > carry[t]:
                        carry[t] = end
        self.fresh, self.carry = fresh, carry
        self.pending = opened if opened[0] is not None else None


def maximize(words, rows, trials=TRIALS, k=RANKS, limit=LIMIT):
    """Return the exact doubled rewards of the three registered relaxations."""
    require(len(words) == (rows+255)//256 and rows >= 0 and k >= 1 and limit > 0
            and trials and all(c >= 0 and a > 0 and b > 0 for c, a, b in trials), "invalid panel")
    program = Frontier(trials, k, limit)
    independent = [0]*len(trials)
    isolated = [0]*len(trials)
    complete = rows//256
    slots = range(len(trials))

    @lru_cache(maxsize=2048)
    def ordinary(s, d, multiplicity):
        out = []
        for c, a, b in trials:
            v = d+c-s
            out.append(2*max(0, b*s-a*max(v, multiplicity*v)))
        return out

    stats = Counter()
    for i, word in enumerate(words):
        d = word >> 45 & 16383
        if not d:
            program.cut()
            continue
        s = (word >> 23 & 8191)-22
        require(s > 0, "nonpositive storage benefit")
        stats["references"] += 1
        stats["displacement"] += s
        u = ordinary(s, d, (word >> 36 & 255)+1)
        if i < complete and possible(word):
            stats["candidates"] += 1
            if not word >> 44 & 1:
                program.cut()
            if not program.history:
                stats["starts"] += 1
            program.extend(s, d, u)
            for t in slots:
                independent[t] += u[t]
        else:
            program.cut()
            for t in slots:
                isolated[t] += u[t]
    result = []
    for t, trial in enumerate(trials):
        values = [x[t]+isolated[t] for x in (independent, program.fresh, program.carry)]
        require(0 <= values[0] <= values[1] <= values[2], "inverted inclusion")
        result.append([*trial, *values])
    return dict(stats=stats+program.stats, scores=result)


def upper(panel, grant):
    """Intersect all scalar ceilings, retaining the price that gave the smallest one."""
    total = panel["stats"].get("displacement", 0)
    best = {s: [[total, None] for _ in range(3)] for s in grant}
    for call, a, b, *scores in panel["scores"]:
        key = str(call)
        for arm, value in enumerate(scores):
            bound = (value+2*a*call*grant[key])//(2*b)
            if bound < best[key][arm][0]:
                best[key][arm] = [bound, [a, b]]
    return best
