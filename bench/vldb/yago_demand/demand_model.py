"""Integer prices for a fixed logical POS order and workload of complete frame requests."""

from collections import Counter
from dataclasses import dataclass
from itertools import accumulate

DENOM = 1000
REFERENCE = 22
DONOR_LIMIT = 12_342
MAX_GROUP = 16
PRIMARY_LIMIT = 256 << 10


def require(condition, message):
    if not condition:
        raise ValueError(message)


def natural(n):
    return type(n) is int and n >= 0


@dataclass(frozen=True)
class Limits:
    call: int
    group: int = MAX_GROUP
    bytes: int = DONOR_LIMIT

    def __post_init__(self):
        require(natural(self.call) and natural(self.group) and self.group
                and natural(self.bytes) and self.bytes, "invalid batch limits")


class Problem:
    """An offer maps one POS rank to consecutive OSP donors. Links certify safe pair continuations."""

    def __init__(self, local, lengths, offers, links, requests, limits):
        self.local, self.lengths = tuple(local), tuple(lengths)
        self.offers = {i: tuple(donors) for i, donors in offers.items()}
        self.links = frozenset(links)  # right POS rank, with a legal continuation from rank - 1
        self.limits = limits
        local, lengths, offers = self.local, self.lengths, self.offers
        self.offsets = list(accumulate(lengths, initial=0))
        require(all(natural(n) and n > REFERENCE for n in local), "invalid primary size")
        require(all(natural(n) and n for n in lengths), "invalid donor size")
        self.payload = {}
        for i, need in self.offers.items():
            require(natural(i) and i < len(local) and len(need) in (1, 2)
                    and all(natural(j) and j < len(lengths) for j in need)
                    and (len(need) == 1 or need[0] + 1 == need[1]), "invalid offer")
            self.payload[i] = sum(lengths[j] for j in need)
            require(self.payload[i] <= limits.bytes, "cannot serve even one offer")
        for i in self.links:
            require(natural(i) and i in offers and i - 1 in offers and len(offers[i]) == len(offers[i-1]) == 2
                    and offers[i][0] == offers[i-1][1], "invalid continuation")
        workloads = Counter()
        for ranks, weight in requests:
            ranks = tuple(ranks)
            require(natural(weight) and all(natural(i) and i < len(local) for i in ranks)
                    and list(ranks) == sorted(set(ranks)) and ranks, "invalid demand")
            if weight:
                workloads[ranks] += weight
        self.queries = tuple(sorted(workloads.items()))
        self.load = [0] * len(local)
        for ranks, weight in self.queries:
            for i in ranks:
                self.load[i] += weight
        self.reward = {i: (DENOM + self.load[i]) * (local[i] - REFERENCE) for i in offers}
        self.margin = {i: self.reward[i] - self.load[i] * (self.payload[i] + limits.call) for i in offers}

    def independent(self):
        """Exact when every required reference is fetched and charged separately."""
        return frozenset(i for i, reward in self.margin.items() if reward > 0)

    def sections(self, ranks):
        """Maximal chains of eligible consecutive ranks, in the supplied ascending demand."""
        chain = []
        for i in ranks:
            if chain and (i != chain[-1] + 1 or i not in self.links):
                yield chain
                chain = []
            chain.append(i)
        if chain:
            yield chain

    def uncapped_charge(self, selected, ranks):
        """For sorted distinct requested donors, pay the lesser of overread bytes and one call per gap."""
        need = sorted({d for i in ranks if i in selected for d in self.offers[i]})
        previous = None
        cost = 0
        for d in need:
            gap = self.offsets[d] - self.offsets[previous + 1] if previous is not None else self.limits.call
            cost += self.lengths[d] + min(self.limits.call, gap)
            previous = d
        return cost

    def batches(self, selected, ranks, *, reuse=False, cuts=()):
        """Shortest legal partition. Optionally forbid a donor group crossing a primary boundary."""
        for chain in self.sections(i for i in ranks if i in selected):
            dp = [0]
            trace = []
            for j in range(1, len(chain) + 1):
                donors = set()
                size = 0
                best = None
                for start in range(j - 1, max(-1, j - self.limits.group - 1), -1):
                    frame = self.offers[chain[start]]
                    for donor in frame:
                        if donor not in donors:
                            donors.add(donor)
                            size += self.lengths[donor]
                    payload = size - (self.lengths[frame[0]] if reuse and start else 0)
                    if payload > self.limits.bytes:
                        break
                    candidate = dp[start] + payload + self.limits.call, start
                    best = candidate if best is None else min(best, candidate)
                    if chain[start] in cuts:
                        break
                require(best is not None, "no feasible batch")
                dp.append(best[0])
                trace.append(best[1])
            end = len(chain)
            result = []
            while end:
                start = trace[end - 1]
                result.append((chain[start], chain[end - 1] + 1, dp[end] - dp[start]))
                end = start
            yield from reversed(result)

    def batch_charge(self, selected, ranks, *, reuse=False, cuts=()):
        return sum(price for _, _, price in self.batches(selected, ranks, reuse=reuse, cuts=cuts))

    def greedy_charge(self, selected, ranks, *, reuse=False, cuts=()):
        """Take the longest legal prefix at every call. Eligibility is decided before pricing."""
        cost = 0
        for chain in self.sections(i for i in ranks if i in selected):
            count = payload = 0
            for i in chain:
                incremental = self.lengths[self.offers[i][-1]]
                if not count or i in cuts or count == self.limits.group or payload + incremental > self.limits.bytes:
                    payload = incremental if reuse and count else self.payload[i]
                    count = 1
                    cost += self.limits.call + payload
                else:
                    count += 1
                    payload += incremental
                    cost += incremental
        return cost

    def evaluate(self, selected, charge):
        """Reward versus all-inline, in thousandths of a byte. Count primary bytes but omit fixed calls."""
        require(set(selected) <= self.offers.keys(), "selected nonexistent descriptor")
        reward = sum(self.reward[i] for i in selected)
        donor = sum(weight * charge(selected, ranks) for ranks, weight in self.queries)
        return dict(selected=len(selected), stored_saving=sum(self.local[i] - REFERENCE for i in selected),
                    weighted_saving=reward, donor=donor, gain=reward - donor)
