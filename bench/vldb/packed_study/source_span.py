"""Exact short-trace occupancy frontier and physical replay of retained source owners."""
from collections import Counter
from dataclasses import dataclass
from itertools import product

from batch_io import physical
from clip_price import Session
from clip_return import Returning
from role_checks import require
from role_cost import runs


@dataclass(frozen=True)
class Offer:
    """A granted source call can start a persistent entry at its full-prefix price."""
    source: str
    price: int
    slack: int
    payload: int
    reads: int


def frontier(trace):
    """Enumerate start combinations on a fixed, non-evicting trace."""
    require(1 <= len(trace) <= 4, "short trace bound")
    require(all(min(o.price, o.slack, o.payload, o.reads) >= 0 for o in trace), "negative offer")
    names = sorted({o.source for o in trace if o.price})
    require(len(names) <= 2, "source count bound")
    choices = []
    for key in names:
        candidates = [i for i, o in enumerate(trace) if o.source == key and o.price]
        require(len({trace[i].price for i in candidates}) == 1, "changing full-prefix charge")
        # Starting at the final occurrence cannot avoid a positive read.
        choices.append([None, *candidates[:-1]])
    for positions in product(*choices):
        first = {k: i for k, i in zip(names, positions, strict=True) if i is not None}
        live = paid = saved = reads = 0
        for t, step in enumerate(trace):
            mark = first.get(step.source)
            if mark == t:
                live += step.price
            if live > step.slack:
                break
            paid += live
            if step.price and mark is not None and mark < t:
                saved += step.payload
                reads += step.reads
        else:
            yield dict(at=first, resident=live, occupancy=paid, saved=saved, reads=reads)


def best(front, rent):
    """Rent is in sixteenths of a read byte per reserved byte per call."""
    require(rent >= 0, "negative rent")
    return max(front, key=lambda p: (16*p["saved"] - rent*p["occupancy"],
                                     p["reads"], -p["occupancy"], -p["resident"]))


def charge(side, density):
    n = len(side.values)
    if n < 512:
        return 0
    words = 1 + (side.values[-1] >> 6) - (side.values[0] >> 6)
    if 2*words > density*n:
        return 0
    return 176 + 8 * (words + (len(side.frames())+63)//64)


class Replay(Returning):
    """One immutable POS snapshot. No driver is a target in this four-call trial."""
    def __init__(self, graph, members, budget, density, mode, *, schedule=None):
        super().__init__(graph, members, budget, "combined")
        require(mode in ("baseline", "fixed", "eager", "protect", "defer", "spare"), "unknown policy")
        require((mode == "fixed") == (schedule is not None), "missing or unexpected schedule")
        require(density in (1, 2, 4), "unsupported density")
        self.schedule = schedule
        self.mode_source = mode
        self.density = density
        self.sources = {}
        self.reclaimed = 0
        self.attempted = set()
        self.geometry = {}
        self.source_total = 0
        self.trace = []
        self.work = []

    def trim(self, request):
        if self.mode_source != "spare" or request + self.retained - self.source_total > self.limit:
            return
        while request + self.retained > self.limit:
            price = self.sources.pop(next(iter(self.sources)))
            self.source_total -= price
            self.retained -= price
            self.reclaimed += price

    def select(self, name, ranks, stats):
        if name not in self.masks:
            need = charge(self.graph.lists[name], 1)
            if need <= self.limit//2:
                self.trim(stats["paid"] + need)
        selected = super().select(name, ranks, stats)
        self.peak = max(self.peak, self.retained + stats["paid"])
        return selected

    def step(self, names, info, evidence=None):
        self.reclaimed = 0
        self.peak = self.retained
        self.trim(info["asked"])
        self.current = names[0]
        self.source_shape = None
        self.replay = False
        self.new = 0
        self.cost = 0
        self.source_io = (0, 0)
        stats = Counter(super().invoke(names, info))
        stats["high"] = max(stats["high"], self.peak)
        if evidence is not None:
            expected, events = evidence
            require(stats == expected, "unrecovered baseline")
            if self.source_shape is not None:
                require(self.source_shape in events["packed_access"], "source frame mismatch")
        self.trace.append(Offer(names[0], self.cost, self.limit - stats["high"], *self.source_io))
        stats.update(source=self.source_total, saved_scope=int(self.replay), added=self.new,
                     reclaimed=self.reclaimed,
                     source_bytes=self.source_io[0], source_calls=self.source_io[1])
        require(stats["high"] <= self.limit, "overdraft")
        self.work.append(stats)

    def direct(self, stats, info, names):
        key = names[0]
        source = info["projected"][0]
        span = (source.start, source.end)
        require(self.geometry.setdefault(key, span) == span, "changed source extent")
        cost = charge(self.graph.lists[key], self.density)
        self.cost = cost if cost <= self.limit//2 else 0
        self.replay = key in self.sources
        mode = self.mode_source
        if mode == "spare" and not info["single"]:
            self.cost = 0
            self.replay = False
        if self.cost and not self.replay and mode != "baseline":
            headroom = 0
            if mode == "protect":
                headroom = sum(charge(self.graph.lists[name], 1) for name in names[1:]
                               if name not in self.masks)
            enough = self.retained + stats["paid"] + headroom + self.cost <= self.limit
            ready = mode != "defer" or key in self.attempted
            if self.schedule is not None:
                ready = self.schedule.get(key) == len(self.work)
            if ready and enough:
                self.sources[key] = self.cost
                self.retained += self.cost
                self.source_total += self.cost
                self.new = self.cost
            self.attempted.add(key)
        self.peak = max(self.peak, self.retained + stats["paid"])
        super().direct(stats, info, names)

    def physical(self, stats, side, ranks):
        if self.current is not None:
            self.current = None
            if self.replay:
                return
            # Peek with no memo side effect. The baseline reader below
            # performs the actual memo swaps in physical frame order.
            saved = {k for k in side.edges() & ranks
                     if k[1] in self.clock.memo or k[1] in self.clock.reference}
            self.source_shape = physical(side, ranks - saved, self.graph.sizes)
            self.source_io = self.source_shape["payload_bytes"], runs(ranks - saved)
        super().physical(stats, side, ranks)

    def groups(self, source, info):
        if self.replay:
            # Complete masks suppress physical reads and their memo hints.
            return Session.groups(self, source, info)
        return super().groups(source, info)
