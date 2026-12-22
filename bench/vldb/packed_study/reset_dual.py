"""Exact scalar relaxation of storage subject to the worst sorted-key reset charge."""
from dataclasses import dataclass
from math import gcd

from carry_cuts import MAX_LABELS, viable
from frame_transfer import CAP
from stream_certificate import require
from sweep_budget import END, boundaries, slope


@dataclass(frozen=True)
class Dual:
    call: int
    a: int
    b: int
    positive: int = 0

    def __post_init__(self):
        require(min(self.call, self.a, self.b, self.positive) >= 0 and
                (self.b > 0) != (self.positive > 0), "invalid dual objective")

    def fee(self, width, donor):
        d = donor+self.call+22-width
        return self.a*d, self.b*(width-22) + self.positive*(d > 0)

    def options(self, word):
        width, donor = word >> 23 & 8191, word >> 45 & 16383
        if donor:
            v, saving = self.fee(width, donor)
            if donor+self.call <= width-22:
                return [(22, v, saving, 1)]
            return [(width, 0, 0, 0), (22, v, saving, 1)]
        return [(width, 0, 0, 0)]


def threshold(words, call, saving, reserve):
    cut, _ = boundaries(words, call, saving, reserve, 0)
    if cut.key == END:
        return Dual(call, 0, 1), cut.upper
    for word in words:
        donor = word >> 45 & 16383
        if donor:
            gain = (word >> 23 & 8191)-22
            weight = (donor+call-gain)*((word >> 36 & 255)+1)
            if weight > 0 and slope(weight, gain) == cut.key:
                g = gcd(gain, weight)
                return Dual(call, gain//g, weight//g), cut.upper
    raise ValueError("missing boundary ratio")


def prepend(t, width, cap):
    """Price an additional unheld prefix frame and propagate its contact threshold."""
    if t+width <= cap:
        return 0, t+width
    return 1, width


def reverse(words, region, dual, mask, cap, tape, work):
    start, end = region
    price = dual.a*dual.call
    frontier = [(cap, 0)]
    tape.reset()
    base_t = cap
    for rank in range(end-1, start-1, -1):
        word = words[rank]
        m = (word >> 36 & 255)+1
        continued = rank > start and word >> 44 & 1
        local = word >> 23 & 8191
        base_inc, up = prepend(base_t, local, cap)
        base_t = (local if m > 1 else up) if continued else cap
        trials = []
        for width, v, saving, bit in dual.options(word):
            for child, (t, p) in enumerate(frontier):
                inc, new = prepend(t, width, cap)
                correction = price*(inc-base_inc)
                if m > 1:
                    # One first-key use, m-2 optional singletons and one optional final contact.
                    correction = (m-2)*max(0, v)+max(0, v+correction)
                    new = width
                cost = p+v-saving+correction
                trials.append((new if continued else cap, cost, 2*child+bit))
        work["reverse_trials"] += len(trials)
        frontier = []
        ceiling = min(x[1] for x in trials)+max(1, price)
        for t, cost, token in sorted(trials):
            if cost < ceiling:
                frontier.append((t, cost))
                tape.append(token)
                ceiling = cost
        require(0 < len(frontier) <= MAX_LABELS, "reverse limit")
        tape.append(len(frontier))
        work["reverse_peak"] = max(work["reverse_peak"], len(frontier))
    require(len(frontier) == 1, "missing reset")
    cursor = tape.used
    work["tape"] = max(work["tape"], 2*cursor)
    choice = 0
    for rank in range(start, end):
        count = tape[cursor-1]
        cursor -= 1+count
        require(0 <= choice < count and cursor >= 0, "bad tape")
        choice, bit = divmod(tape[cursor+choice], 2)
        mask[rank] = bit
    require(choice == cursor == 0, "dangling choice")
    return frontier[0][1]


def close(states):
    return min(p+max(0, difference) for p, _, _, difference in states)


def forward(words, region, dual, cap, work):
    """Cold and clipped costs stay separate until the entire active key has arrived."""
    price = dual.a*dual.call
    cold = full = 0
    states = [(0, 0, 0, 0)]
    for rank in range(*region):
        word = words[rank]
        local = word >> 23 & 8191
        m = (word >> 36 & 255)+1
        if not word >> 44 & 1:
            states = [(close(states), 0, 0, 0)]
            cold = full = 0
        before = local > cold
        retained = local > full
        cold = (cap if before or m > 1 else cold)-local
        full = 0 if m > 1 else (cap if retained else full)-local
        pending = {}
        for width, v, saving, _ in dual.options(word):
            for p, x, y, difference in states:
                dc = price*(int(width > -x)-before)
                df = price*(int(width > -y)-retained)
                value = p+v+df-saving
                delta = difference+dc-df
                first, last = (-cap if width > -x else x)+width, (-cap if width > -y else y)+width
                if m > 1:
                    value += max(0, delta)+(m-2)*max(0, v)
                    delta = v
                    first, last = width-cap, 0
                pending.setdefault(delta, []).append((value, first, last))
        work["forward_trials"] += sum(map(len, pending.values()))
        states = [(p, x, y, d) for d, rows in pending.items() for p, x, y in viable(rows, price)]
        require(len(states) <= MAX_LABELS, "forward limit")
        work["forward_peak"] = max(work["forward_peak"], len(states))
    return close(states)


def components(words, spans, dual, chosen, tape, cap=CAP):
    value = 0
    work = dict(forward_peak=0, reverse_peak=0, forward_trials=0, reverse_trials=0, tape=0)
    for span in spans:
        x = reverse(words, span, dual, chosen, cap, tape, work)
        y = forward(words, span, dual, cap, work)
        require(x == y, "different minimax dual prices")
        value += x
    return value, work


class Outside:
    """Replayable rank stream with the donor field cleared throughout each fixed component."""
    def __init__(self, words, spans):
        self.words = words
        self.spans = spans

    def __iter__(self):
        pos = 0
        for lo, hi in self.spans:
            for i in range(pos, lo):
                yield self.words[i]
            for _ in range(lo, hi):
                yield 0
            pos = hi
        for i in range(pos, len(self.words)):
            yield self.words[i]


def separated(words, dual):
    score = baseline = 0
    for word in words:
        donor = word >> 45 & 16383
        if donor:
            width = word >> 23 & 8191
            v, gain = dual.fee(width, donor)
            if donor+dual.call <= width-22:
                baseline += v-gain
            score += min(0, v+(word >> 36 & 255)*max(v, 0)-gain)
    return score, baseline
