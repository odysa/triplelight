"""Rank visible direct states and ordered lookup paths without retaining a literal clock."""

from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate

from . import role_finger as probe
from .role_costs import require


PRIOR = -1
SKIPPED = -2
CANDIDATE = -3


def maximum(m, instrumented):
    """At most two distinct selected literals per owner."""
    if m == 0:
        return 1
    if instrumented:
        return (1 << m) + 4*m*3**(m-1)
    return 3**m + 2*m*3**(m-1)


@dataclass(frozen=True, order=True)
class Start:
    value: int
    owner: int
    status: int


class Register:
    """Negative statuses encode prior and unseen. Other values count certified literals."""

    def __init__(self, owners, instrumented):
        self.m = len(owners)
        self.keys = tuple(a for a, *_ in owners)
        self.goals = tuple(tuple(z) for _, *z in owners)
        self.instrumented = instrumented
        self.start = {}
        self.empty = (CANDIDATE,) * self.m
        seen = set()
        for i, (a, *z) in enumerate(owners):
            require(1 <= len(z) <= 2 and z == sorted(set(z)) and a <= z[0]
                    and (i == 0 or a > self.keys[i-1]) and not seen.intersection((a, *z)),
                    "invalid rank order or selected literals")
            seen.update((a, *z))
            self.start[i, SKIPPED] = Start(a, i, SKIPPED)
            for h, x in enumerate((a, *z)):
                if h < len(z) and x == z[h]:
                    continue
                if instrumented or h < len(z):
                    self.start[i, h] = Start(x, i, h)
        self.blocks = []
        sizes = []
        events = list(self.start.values())
        if not instrumented:
            # A final selected literal changes the available choices for later
            # events without starting a new pending phase of its own.
            events.extend(Start(z[-1], i, PRIOR) for i, z in enumerate(self.goals))
        events.sort()
        for t in range(self.m+1):
            suffix = 1 << max(0, self.m-1-t)
            self.blocks.append((t, None))
            sizes.append(suffix)
            choices = [1] * t
            total = 1
            for event in events:
                i = event.owner
                if i >= t:
                    continue
                total //= choices[i]
                if event.status != PRIOR:
                    self.blocks.append((t, event))
                    sizes.append(suffix*total)
                choices[i] = len(self.options(i, event.value))
                total *= choices[i]
        self.index = {block: i for i, block in enumerate(self.blocks)}
        self.offsets = tuple(accumulate(sizes, initial=0))

    @property
    def states(self):
        return self.offsets[-1]

    def pending(self, i, x):
        n = bisect_right(self.goals[i], x)
        return n if self.instrumented or n < len(self.goals[i]) else PRIOR

    def options(self, i, cut):
        if cut is None or self.keys[i] > cut:
            return (PRIOR,)
        phase = self.pending(i, cut)
        return (PRIOR, SKIPPED) if phase == PRIOR else (PRIOR, SKIPPED, phase)

    def digits(self, t, event):
        for i in range(t):
            if event is not None and i == event.owner:
                yield (event.status,)
            else:
                yield self.options(i, None if event is None else event.value)

    def rank(self, state):
        require(len(state) == self.m, "wrong width")
        t = state.index(CANDIDATE) if CANDIDATE in state else self.m
        event = max((self.start[i, h] for i, h in enumerate(state[:t]) if h != PRIOR), default=None)
        value = 0
        for h in state[t+1:]:
            require(h in (CANDIDATE, PRIOR), "invalid suffix")
            value = 2*value + int(h == PRIOR)
        for i, digit in enumerate(self.digits(t, event)):
            value = len(digit)*value + digit.index(state[i])
        block = self.index[t, event]
        number = self.offsets[block] + value
        require(number < self.offsets[block+1], "rank overflow")
        return number

    def unrank(self, number):
        require(0 <= number < self.states, "code range")
        block = bisect_right(self.offsets, number)-1
        t, event = self.blocks[block]
        value = number - self.offsets[block]
        state = list(self.empty)
        for i, digit in reversed(list(enumerate(self.digits(t, event)))):
            value, k = divmod(value, len(digit))
            state[i] = digit[k]
        for i in reversed(range(t+1, self.m)):
            value, bit = divmod(value, 2)
            state[i] = PRIOR if bit else CANDIDATE
        require(not value, "invalid suffix bits")
        return tuple(state)

    def emit(self, state, literal, leader=True):
        """Only legal ordered arrivals are assumed. None denotes the list end."""
        if literal is None:
            return tuple(PRIOR if h >= PRIOR else CANDIDATE for h in state), []
        issue, position, trace = None, 0, []
        if leader:
            eligible = sum(1 << i for i, h in enumerate(state) if h == CANDIDATE)
            issue, position, trace = probe.probe(self.keys, eligible, literal)
        result = []
        for i, h in enumerate(state):
            if i == issue or h >= 0:
                h = self.pending(i, literal)
            elif h == CANDIDATE and i < position:
                h = SKIPPED
            result.append(h)
        return tuple(result), trace

    def answers(self, state):
        """All immediate verdicts plus whether to charge a saved-literal comparison."""
        return tuple((h == PRIOR or h > j, self.instrumented and h >= 0)
                     for i, h in enumerate(state) for j in range(len(self.goals[i])))

    def signature(self, state):
        later, _ = self.emit(state, None)
        above = max((z[-1] for z in self.goals), default=0)+3
        _, trace = self.emit(state, above)
        return self.answers(state), self.answers(later), tuple(trace)
