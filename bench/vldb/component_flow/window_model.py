"""Independent owner-read, segment-probe and overlapping capacity predictions."""

from bisect import bisect_left
from functools import lru_cache

from . import linear_model as deep
from . import physical_cost as shallow
from .linear_check import execute
from .validate import prove

WIDTH = 8
DEEP = deep.ARMS + ("window-batch", "window-linear-batch")
SHALLOW = shallow.ARMS + tuple(
    prefix + arm for prefix in ("window-", "linear-", "window-linear-") for arm in shallow.ARMS[3:]
)
EXTRA = ["reads", "directory"]


def settings(case):
    yield from case.settings()
    for name, width in [("links", 16), ("tiers", 24)]:
        exact = case.n * width + WIDTH * 8
        for label, value in [("short", exact - 1), ("exact", exact)]:
            yield f"{name}-window-{label}", value, case.n + 1, 1 << 22


class Windows(deep.Walk):
    """The old and new widths differ only by a fixed scratch grant.
    Recover live window boundaries from cumulative discovered counts.
    """

    def __init__(self, case, arm, quota, limit, work):
        # Giving the old model 64 extra bytes leaves the new frontier budget.
        super().__init__(case, arm, quota + 8 * WIDTH, limit, work)
        self.ends = []
        self.ready = []
        self.reads = 0

    def allocate(self, width):
        n = super().allocate(width)
        self.ends.append(self.capacity)
        return n

    def step(self, kind, n=1):
        if kind == "leading":
            if len(self.ready) < self.r["batches"]:
                self.ready.append(self.n)
            if self.r["batches"] > 1:
                # A denied seek can read its lane owner before the check.
                self.reads += min(n, self.ceiling - self.r["work"] + 1)
        super().step(kind, n)

    def expand(self, i):
        self.reads += int(i > 0)
        super().expand(i)

    def outcome(self):
        try:
            decision = self.prove()
        except deep.Stop as cutoff:
            decision = str(cutoff)
        if decision == "Empty":
            self.ready.append(self.n)
        prev = directory = 0
        for bound in self.ready[1:]:
            stop = min(bound, prev + WIDTH)
            first = bisect_left(self.ends, prev)
            last = bisect_left(self.ends, stop)
            # Include the preceding segment if a new one starts at lane
            # zero. A partial window also tests for an absent next segment.
            directory += last - first + 1 + int(stop - prev < WIDTH)
            prev = stop
        self.r["scratch"] = 8 * WIDTH
        return dict(decision=decision, reads=self.reads, directory=directory, **self.r)


def predict_deep(case, arm, quota, vertices, work):
    if arm.startswith("window-"):
        return Windows(case, arm[7:], quota, vertices, work).outcome()
    return dict(reads=0, directory=0, **deep.prediction(case, arm, quota, vertices, work))


@lru_cache(maxsize=16384)
def probes(n, maximum, linear):
    # Serial fixture dictionaries start with eight fixed terms, then
    # x_i, leaf_i and one shared leaf predicate for i=0..maximum.
    start = 11 + 2 * maximum
    indices = range(start, start + n)
    if linear:
        c, h, _ = execute([deep.reverse(i) for i in indices])
        return 3 * n - 2 + c + h
    slots = 2 * n
    used = set()
    total = 0
    for i in indices:
        pos = (deep.mixed(i) * slots) >> 64
        total += 1
        while pos in used:
            pos = (pos + 1) % slots
            total += 1
        used.add(pos)
    return total


def predictions(case):
    n = len(case.primary)
    maximum = max((k for row in case.primary + case.fixed for k in row), default=0)
    controls = {arm: shallow.predict(case, arm) for arm in shallow.ARMS}
    for arm in SHALLOW:
        window = arm.startswith("window-")
        tag = arm.removeprefix("window-")
        linear = tag.startswith("linear-")
        r = dict(controls[tag.removeprefix("linear-")], reads=0, directory=0)
        if arm != "off":
            r["probes"] = probes(n, maximum, linear)
            if linear:
                r.update(initialization=0, frontier=16 * n)
            if window:
                empty = r["decision"] == "Empty"
                prove(r["batches"] == 2 and n <= 8, "shallow window assumptions")
                r.update(scratch=8 * n, reads=r["leading"] - 1 + n * empty, directory=1 + 2 * empty)
        yield arm, r
