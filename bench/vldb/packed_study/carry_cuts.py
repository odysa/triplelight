"""Exact choice of primary POS cuts over a mixture of independent scans and terminal reuse."""
from array import array
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import gcd

from frame_transfer import CAP
from stream_certificate import require


MAX_LABELS = 1024
MAX_TAPE = 24 << 20


class Trace:
    """Reuse dead rank metadata, then keep a bounded high-water buffer across components."""
    def __init__(self, storage=()):
        self.first = storage
        self.more = array("H")
        self.used = 0

    def reset(self):
        self.used = 0

    def append(self, token):
        require((self.used+1)*2 <= MAX_TAPE, "witness tape limit")
        index = self.used-len(self.first)
        if index < 0:
            self.first[self.used] = token
        elif index < len(self.more):
            self.more[index] = token
        else:
            self.more.append(token)
        self.used += 1

    def __getitem__(self, i):
        return self.first[i] if i < len(self.first) else self.more[i-len(self.first)]


@dataclass(frozen=True)
class Price:
    q: int
    c: int
    batch: int | None

    def __post_init__(self):
        require(self.q >= 0 and self.c >= 0 and (self.batch is None or self.batch > 0),
                "negative price or invalid window")

    @property
    def factors(self):
        whole = self.batch or 1
        cold = int(self.batch is not None)
        return cold, whole-cold, self.q, self.q*self.c

    @property
    def bound(self):
        # At most two boundary representations induce residues in the current key.
        return max(1, 2*self.q*self.c//gcd(1000, self.q))

    def charge(self, bill):
        a, b, q, k = self.factors
        return (1000*(a+b)*bill["stored"] + q*(a*bill["bytes"][0]+b*bill["bytes"][1])
                + k*(a*bill["calls"][0]+b*bill["calls"][1]))


def regions(words, cap=CAP):
    """Merge only intersecting over-cap key intervals. Bounds are half-open."""
    result = []
    keys = mass = peak = 0

    def close(lo, hi, total):
        nonlocal keys, mass, peak
        if total > cap:
            keys += 1
            mass += total
            peak = max(peak, total)
            if result and lo < result[-1][1]:
                result[-1] = (result[-1][0], hi)
            else:
                result.append((lo, hi))

    start = used = 0
    for i, word in enumerate(words):
        size = word >> 23 & 8191
        require(22 < size <= cap, "unsupported width")
        if not word >> 44 & 1:
            close(start, i, used)
            start, used = i, 0
        used += size
        if word >> 36 & 255:
            close(start, i+1, used)
            start, used = i, size
    close(start, len(words), used)
    return result, dict(keys=keys, mass=mass, peak=peak, components=len(result),
                        ranks=sum(j-i for i, j in result), longest=max((j-i for i, j in result),
                                                                     default=0))


def local(words, price, scratch=None):
    a, b, q, k = price.factors
    choices = scratch if scratch is not None else bytearray(len(words))
    for i, word in enumerate(words):
        donor = word >> 45 & 16383
        if donor:
            copies = a*((word >> 36 & 255)+1)+b
            saving = (word >> 23 & 8191)-22
            choices[i] = saving*(1000*(a+b)+q*copies) > copies*(q*donor+k)
        else:
            choices[i] = 0
    return choices


def invoice(words, selected, cap=CAP, lo=0, hi=None):
    """Check fees by an independent scan. Deliberately no decisions in this path."""
    cold_cost = full_cost = cold_calls = full_calls = refs = stored = 0
    cold_used = full_used = 0
    for i in range(lo, len(words) if hi is None else hi):
        word = words[i]
        m = (word >> 36 & 255)+1
        if selected[i]:
            d = word >> 45 & 16383
            require(d > 0 and selected[i] == 1, "invalid descriptor")
            width = 22
            refs += 1
            cold_calls += m
            full_calls += 1
        else:
            width, d = (word >> 23 & 8191), 0
        stored += width
        cold_cost += m*(width+d)
        full_cost += width+d
        if not word >> 44 & 1:
            cold_used = full_used = 0
        if not cold_used or cold_used+width > cap:
            cold_calls += 1
            cold_used = 0
        if not full_used or full_used+width > cap:
            full_calls += 1
            full_used = 0
        if m > 1:
            cold_calls += m-1
            cold_used, full_used = width, 0
        else:
            cold_used += width
            full_used += width
    return dict(stored=stored, references=refs, bytes=[cold_cost, full_cost],
                calls=[cold_calls, full_calls])


def reverse(words, span, selected, price, cap, work, tape):
    """Price a suffix by its empty cost and minimum room that saves one primary call."""
    lo, hi = span
    a, b, q, k = price.factors
    bound = price.bound
    frontier = [(cap, 0)]
    tape.reset()
    for i in range(hi-1, lo-1, -1):
        word = words[i]
        m, donor = (word >> 36 & 255)+1, (word >> 45 & 16383)
        options = [((word >> 23 & 8191), 0)]
        if donor:
            options.append((22, q*donor+k))
        carries = i > lo and word >> 44 & 1
        kinds = a*m+b
        trials = []
        for ref, (w, fee) in enumerate(options):
            fixed = 1000*(a+b)*w + kinds*(q*w+fee+k)
            for child, (t, p) in enumerate(frontier):
                fits = t+w <= cap
                limit = w+t if m == 1 and fits else w
                debit = fixed+p - (k*(a+b if m == 1 else a) if fits else 0)
                trials.append((limit if carries else cap, debit, 2*child+ref))
        work["reverse_trials"] += len(trials)
        # Cost ties can be discarded. The certificate concerns the minimum score.
        ceiling = min(x[1] for x in trials)+max(1, k*(a+b))
        frontier = []
        for t, p, token in sorted(trials):
            if p < ceiling:
                frontier.append((t, p))
                ceiling = p
                tape.append(token)
        n = len(frontier)
        require(0 < n <= bound and n <= MAX_LABELS, "reverse frontier limit")
        tape.append(n)
        work["reverse_peak"] = max(work["reverse_peak"], n)
    work["tape_bytes"] = max(work["tape_bytes"], tape.used*2)
    require(len(frontier) == 1, "component lacks reset")
    child = 0
    end = tape.used
    for i in range(lo, hi):
        n = tape[end-1]
        end -= n+1
        require(child < n and end >= 0, "bad continuation witness")
        child, bit = divmod(tape[end+child], 2)
        work["differences"] += int(selected[i] != bit)
        selected[i] = bit
    require(end == child == 0, "invalid initial state")
    return frontier[0][1]


def viable(trials, maximum):
    """For later continuations only one call per endpoint can still be recovered."""
    band = min(trials)[0]+max(maximum, 1)
    result = []
    first, second = [], []
    for row in sorted(trials):
        cost, x, y = row
        if cost >= band:
            break
        # Prefix maxima of the second free-room coordinate, ordered by decreasing first.
        j = bisect_right(first, x)
        if j and second[j-1] >= -y:
            continue
        i = bisect_left(first, x)
        stop = bisect_right(second, -y)
        first[i:stop] = [x]
        second[i:stop] = [-y]
        result.append(row)
        require(len(result) <= MAX_LABELS, "forward frontier limit")
    return result


def forward(words, span, price, cap, work):
    """Independent optimum by dominance on both actual free-room coordinates."""
    a, b, q, k = price.factors
    states = [(0, 0, 0)]
    for i in range(*span):
        word = words[i]
        copies = 1+(word >> 36 & 255)
        continued = bool(word >> 44 & 1)
        donor = word >> 45 & 16383
        trials = []
        for p, neg_first, neg_next in states:
            for shared in range(1+int(donor > 0)):
                size = 22 if shared else word >> 23 & 8191
                first_fit = continued and size <= -neg_first
                next_fit = continued and size <= -neg_next
                x = -neg_first-size if copies == 1 and first_fit else cap-size
                y = 0 if copies > 1 else (-neg_next-size if next_fit else cap-size)
                calls = a*(copies-int(first_fit))+b*int(not next_fit)
                mass = a*copies+b
                score = p + 1000*(a+b)*size + q*mass*(size+shared*donor)
                score += k*(calls+mass*shared)
                trials.append((score, -x if a else 0, -y if b else 0))
        work["forward_trials"] += len(trials)
        states = viable(trials, k*(a+b))
        work["forward_peak"] = max(work["forward_peak"], len(states))
    return states[0][0]


def solve(words, spans, selected, price, cap=CAP, tape=None):
    """Reprice only active components and verify each selected witness in both directions."""
    work = dict(forward_trials=0, reverse_trials=0, forward_peak=0, reverse_peak=0,
                tape_bytes=0, differences=0, improvements=0, saving=0)
    if tape is None:
        tape = Trace()
    for span in spans:
        initial = price.charge(invoice(words, selected, cap, *span))
        exact = reverse(words, span, selected, price, cap, work, tape)
        checked = forward(words, span, price, cap, work)
        witness = price.charge(invoice(words, selected, cap, *span))
        require(checked == exact == witness <= initial, "different component optimum")
        work["improvements"] += int(witness < initial)
        work["saving"] += initial-witness
    return work
