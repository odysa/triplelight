"""Resident rank fences and full-native capped read geometry for two reversible orders."""

from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_duplex"))
from duplex_inputs import natural, require
from demand_model import PRIMARY_LIMIT, REFERENCE


@dataclass(frozen=True)
class Probe:
    """Required POS and OSP ranks, plus an optional native OSP object range for the POS key."""

    pos: tuple = ()
    osp: tuple = ()
    wildcard: tuple = ()

    @property
    def requested(self):
        return self.pos, self.osp


@dataclass(frozen=True)
class Prices:
    call: int
    lookup: int

    def __post_init__(self):
        require(natural(self.call) and natural(self.lookup), "invalid read prices")


class Layout:
    """Preassign fixed stripes from native widths. Omissions cannot change their boundaries."""

    def __init__(self, lengths, offers, limit=PRIMARY_LIMIT):
        self.lengths = lengths
        self.offers = offers
        self.keys = tuple((r, i) for r in (0, 1) for i in sorted(offers[r]))
        self.offsets = tuple(list(accumulate(widths, initial=0)) for widths in lengths)
        self.stripes = []
        require(natural(limit) and len(lengths) == len(offers) == 2, "invalid roles")
        for r, widths in enumerate(lengths):
            require(widths and all(natural(w) and REFERENCE < w <= limit for w in widths), "frame too wide")
            cuts = []
            a = 0
            while a < len(widths):
                cuts.append(a)
                a = bisect_right(self.offsets[r], self.offsets[r][a] + limit, a + 1) - 1
            self.stripes.append(cuts)
            for i, donors in offers[r].items():
                require(natural(i) and i < len(widths) and len(donors) in (1, 2)
                        and (len(donors) == 1 or donors[1] == donors[0] + 1), "invalid offer")
                for j in donors:
                    require(natural(j) and j < len(lengths[1 - r]) and
                            (j not in offers[1 - r] or i in offers[1 - r][j]), "unbacked offer")

    def check(self, probe):
        for r, ranks in enumerate((*probe.requested, probe.wildcard)):
            require(tuple(sorted(set(ranks))) == ranks and
                    all(natural(i) and i < len(self.lengths[min(r, 1)]) for i in ranks), "invalid request")
        if probe.wildcard:
            require(probe.pos and probe.wildcard[-1] - probe.wildcard[0] + 1 == len(probe.wildcard),
                    "wildcard requires a primary key and exact object range")
            for i in probe.pos:
                if i in self.offers[0]:
                    require(set(self.offers[0][i]).intersection(probe.wildcard), "empty object clip")

    def admits(self, r, left, right, call):
        """A bridge is useful only inside one stripe and when the gap costs less than another call."""
        return (self.offsets[r][right] - self.offsets[r][left + 1] < call and
                bisect_right(self.stripes[r], left) == bisect_right(self.stripes[r], right))

    def direct(self, r, ranks, call):
        """Optimal native service of ordered ranks including any cheaper intervening native padding."""
        previous = None
        total = 0
        for i in ranks:
            total += self.lengths[r][i]
            if previous is None or not self.admits(r, previous, i, call):
                total += call
            else:
                total += self.offsets[r][i] - self.offsets[r][previous + 1]
            previous = i
        return total

    def controls(self, probe, call):
        direct = sum(self.direct(r, ranks, call) for r, ranks in enumerate(probe.requested))
        if not probe.wildcard:
            return direct, direct
        alternative = self.direct(1, sorted(set(probe.osp).union(probe.wildcard)), call)
        return direct, min(direct, alternative)

    def potential(self, probe, call):
        """Include every direct or alternate native rank and every possibly cheaper padding gap."""
        data = [set(ranks) for ranks in probe.requested]
        wildcard = set(probe.wildcard)
        data[1].update(wildcard)
        for r, ranks in enumerate(probe.requested):
            if r or not wildcard:
                for i in ranks:
                    data[1 - r].update(self.offers[r].get(i, ()))
        active = []
        for r, ranks in enumerate(data):
            ordered = sorted(ranks)
            for i, j in zip(ordered, ordered[1:]):
                if i + 1 < j and self.admits(r, i, j, call):
                    ranks.update(range(i + 1, j))
            active.extend((r, i) for i in sorted(ranks))
        return active
