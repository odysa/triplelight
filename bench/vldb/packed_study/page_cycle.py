"""Finite page certificates for the regular artificial completion stream, no store data."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import gcd

from output_schedule import ENTRY
from page_prices import Prices, vacancy
from pool_model import PAGE, PAGES, SLOTS, pages
from pos_stream import WD_ROWS
from stream_certificate import require

N = (WD_ROWS+255)//256
CHAINS = SLOTS
PERIOD = (N+CHAINS-1)//CHAINS


def q(length):
    return length+pages(length*ENTRY)


def costs(prices):
    """Every possible run length, including the last direct output at a full arena."""
    area = fees = 0
    for m in range(1, PAGES+2):
        held, after = q(m-1), q(m)
        terminal = prices.close(held, after)
        if terminal is not None:
            yield area+fees+terminal
        if after > PAGES:
            break
        delta = after-held
        fees += prices.transition(delta, delta)
        area += CHAINS*after


def floor(staged, beta):
    """Use the line through lengths nine and ten only after checking all lengths."""
    prices = Prices(vacancy(beta), staged)
    charges = list(costs(prices))
    slope = charges[9]-charges[8]
    ticket = 9*slope-charges[8]
    require(ticket > 0 and all(w >= m*slope-ticket for m, w in enumerate(charges, 1)),
            "invalid support line")
    debit = CHAINS*PERIOD*PAGES
    pairs = -(-(slope*N-debit)//ticket)
    return dict(beta=beta, lengths=len(charges), nine=charges[8], ten=charges[9],
                slope=slope, ticket=ticket, budget=debit, pairs=pairs)


@dataclass(frozen=True)
class Cycle:
    period: int
    stride: int

    @property
    def step(self):
        return (CHAINS*self.stride) % self.period

    def peaks(self):
        """Steady-state ceiling on both release policies over one complete period."""
        advance, period = self.step, self.period
        require(advance and gcd(self.stride, period) == 1, "invalid cycle")
        age = [t*self.stride % period // advance for t in range(period)]
        occupied = sum(q(age[t % period]) for t in range(-CHAINS, 0))
        initial = occupied
        normal = staged = 0
        for t, now in enumerate(age):
            previous = age[(t-CHAINS) % period]
            require(not now or now == previous+1, "invalid progression")
            resident = occupied-q(previous)
            occupied = resident+q(now)
            normal = max(normal, occupied)
            staged = max(staged, resident+q(previous+1) if previous else occupied)
        require(occupied == initial, "unbalanced steady phase")
        return normal, staged

    def lengths(self, offset, count=N):
        """Count all full periods by their two possible run lengths."""
        period, step = self.period, self.step
        width = (count+CHAINS-1)//CHAINS
        short, count_long = divmod(period, step)
        histogram = Counter()
        for chain in range(CHAINS):
            size = min(width, count-chain*width)
            if size <= 0:
                break
            phase = (chain*self.stride+offset) % period
            first = 1 if phase < step else 1+(period-phase+step-1)//step
            histogram[min(size, first)] += 1
            if size <= first:
                continue
            phase = (phase+(first-1)*step) % period
            require(phase < step, "incomplete initial run")
            cycles, remainder = divmod(size-first, period)
            histogram[short] += (step-count_long)*cycles
            histogram[short+1] += count_long*cycles
            while remainder:
                length = min(remainder, (period-phase+step-1)//step)
                histogram[length] += 1
                remainder -= length
                phase = (phase+length*step) % period
        require(sum(k*v for k, v in histogram.items()) == count, "wrong terminal coverage")
        return +histogram

    def result(self, staged, count=N):
        runs, offset = min((self.lengths(off, count).total(), off)
                           for off in range(self.period))
        hist = self.lengths(offset, count)
        peaks = self.peaks()
        require(peaks[int(staged)] <= PAGES, "phase needs extra space")
        require(max(hist) <= 64, "proof requires at most one vector batch per span")
        charged = (lambda m: m if m > 1 else 0) if staged else (lambda m: m-1)
        grants = sum(q(charged(k))*v for k, v in hist.items())
        inserted = sum(charged(k)*v*(PAGE+ENTRY) for k, v in hist.items())
        return dict(period=self.period, stride=self.stride, step=self.step,
                    offset=offset, peak_direct=peaks[0], peak_staged=peaks[1],
                    pairs=runs, calls=2*runs+2, inserted=inserted, grants=grants,
                    lengths={str(k): v for k, v in sorted(hist.items())})


def scout(limit=1500):
    """Exploratory scan near the target rate. Keep the cheapest average frequency."""
    count = 0
    choices = [[], []]
    for period in range(10, limit+1):
        for stride in range(1, period):
            step = (CHAINS*stride) % period
            if 920*step < 100*period < 954*step and gcd(stride, period) == 1:
                count += 1
                for arm, peak in enumerate(Cycle(period, stride).peaks()):
                    if peak <= PAGES:
                        choices[arm].append((Fraction(step, period), period, stride))
    return count, [Cycle(*min(candidates)[1:]) for candidates in choices]


def certificate():
    count, chosen = scout()
    result = dict(frames=N, chains=CHAINS, idle=CHAINS*PERIOD-N, scanned=count)
    for staged, label in enumerate(("direct", "staged")):
        lower = [floor(bool(staged), beta) for beta in (7, 8, 9)]
        schedule = chosen[staged].result(bool(staged))
        require(max(x["pairs"] for x in lower) <= schedule["pairs"], "invalid certificate")
        result[label] = dict(lower=lower, schedule=schedule)
    return result
