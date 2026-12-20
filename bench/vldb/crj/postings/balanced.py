"""Price slowly rising overlap without knowing either final root count."""
from fractions import Fraction
from math import isqrt

from ..oracle.graph import pairs
from .check import Transcript
from .model import Prices, _fund, run


class Phases:
    """Histogram records [price, highest opened count, rounds, dual increment]."""

    def __init__(self):
        self.sources = set()
        self.targets = set()
        self.at = {}
        self.phases = []
        self.reserved = 0

    def open(self, source, target):
        # Include earlier zero-work identities, but never peek at later keys.
        self.sources.add(source)
        self.targets.add(target)
        self.active = max(len(self.sources), len(self.targets))
        self.alpha = isqrt(self.active - 1) + 1

    def fund(self, prices, residual, first, second, f, r):
        if not self.phases or self.phases[-1][0] != self.alpha:
            self.phases.append([self.alpha, self.active, 0, 0])
        owed = []
        for key in (first, second):
            if key in residual:
                if not residual[key]:
                    continue  # Freeze a fully covered cell at its old price.
                residual[key] += self.alpha - self.at[key]
            self.at[key] = self.alpha
            owed.append(key)
        delta = _fund(prices, residual, first, second, f, r)
        for key in owed:
            if not residual[key]:
                self.reserved += self.alpha
        phase = self.phases[-1]
        phase[1] = self.active
        phase[2] += 1
        phase[3] += delta
        return delta


def predict(graph, demands, plus, inverse, meeting, *, audit=None):
    book = Phases()
    tariff = Prices(beta=1, price=book.at.__getitem__)
    trial = run(graph, demands, plus, inverse, meeting=meeting, advance=True, prices=tariff,
                bidder=book, audit=audit)
    stats = trial.stats()
    stats.update(phase_bid=book.phases, reserved=book.reserved + trial.events,
                 alpha_max=book.phases[-1][0] if book.phases else 0)
    return stats, trial.answers


def replay(graph, obj, *, observer=None, **_):
    audit = Transcript(obj, graph)
    demands = pairs(obj["pairs"])
    if len(demands) != len(set(demands)) or audit.advance:
        raise ValueError("expected one frozen control per unique demand")
    memo = run(graph, demands, obj["plus"], obj["inverse"], meeting=audit.meeting, advance=False, audit=audit)
    stats, answers = predict(graph, demands, obj["plus"], obj["inverse"], audit.meeting, audit=observer)
    if answers != memo.answers:
        raise ArithmeticError("adaptive policy changed a verdict")
    return dict(pairs=len(demands), model=obj["strategy"], positive=sum(answers.values()),
                alpha=0, beta=1, memo=memo.stats(), union=stats)


def verify(stats, roots, posting, delivery):
    """Check all prefix dual bounds and two independent normalized charges."""
    if any(type(v) is not int or v < 0 for k, v in stats.items() if k != "phase_bid"):
        raise ValueError("invalid phase counter")
    upper = isqrt(roots-1) + 1 if roots else 0
    last = rounds = dual = 0
    cell = together = Fraction()
    constraints = []
    for phase in stats["phase_bid"]:
        if len(phase) != 4 or any(type(x) is not int or x < 1 for x in phase):
            raise ValueError("invalid phase histogram")
        j, active, bids, delta = phase
        if (not last < j <= upper or not (j-1)**2 < active <= min(roots, j*j)
                or not bids <= delta <= (j+1)*bids):
            raise ValueError("invalid phase or bid size")
        rounds += bids
        dual += delta
        cell += Fraction(delta, j)
        together += Fraction(delta, j+1)
        if dual > min((j+active)*posting, (j+1)*delivery):
            raise ValueError("a dual prefix exceeds a feasible cap")
        constraints.append((j, active, dual))
        last = j
    if (last != stats["alpha_max"] or dual != stats["dual"] or rounds != stats["rounds"]
            or stats["events"] != stats["items"] + stats["reused"]
            or stats["edges"] != stats["edge_items"] + stats["reused_edges"]
            or stats["edge_items"] > stats["items"] or stats["reused_edges"] > stats["reused"]
            or not rounds <= stats["events"] <= 2*rounds
            or not dual <= stats["paid"] <= stats["reserved"] <= 2*dual
            or not stats["items"] + stats["events"] <= stats["paid"] <= last*stats["items"] + stats["events"]
            or stats["reserved"] < stats["events"] + stats["funded"]
            or not posting <= stats["items"] <= stats["funded"] <= 2*cell <= 4*last*posting
            or stats["funded"] > min(stats["events"], 2*together)
            or not delivery <= stats["events"] <= 2*dual <= 2*(last+1)*delivery):
        raise ValueError("inconsistent adaptive bidding or bicriteria certificate")
    return constraints


def lower(constraints, alpha, beta):
    """Integral two-variable relaxation from phase aggregates alone."""
    lo = max(((y+j+m-1)//(j+m) for j, m, y in constraints), default=0)
    hi = max(((y+j)//(j+1) for j, _, y in constraints), default=0)

    def objective(u):
        events = max((y-j*u for j, _, y in constraints), default=0)
        return alpha*u + beta*max(u, events)

    # The maximum of affine functions on integer u has monotone differences.
    while lo < hi:
        mid = (lo + hi)//2
        if objective(mid) <= objective(mid+1):
            hi = mid
        else:
            lo = mid+1
    return objective(lo)
