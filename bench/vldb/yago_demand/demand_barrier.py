"""Subpath certificates for compulsory donor traffic, including unrestricted per-request reuse."""

from collections import Counter
from fractions import Fraction

from demand_model import DONOR_LIMIT, MAX_GROUP, PRIMARY_LIMIT, REFERENCE, require

FRAME_MAX = 27 + 24 * 256
READ_CAP = PRIMARY_LIMIT - DONOR_LIMIT
PRICE_MAX = 256


def paths(scene, profile, mode):
    """Partition eligible offers by their one-donor overlaps. Keep the physical order for ideal reuse."""
    order = sorted(scene.offers, key=scene.offers.__getitem__)
    uses = Counter(j for v in scene.offers.values() for j in v)
    require(max(uses.values(), default=0) <= 2, "donor used more than twice")
    strict = set(profile["links"])
    runs = []
    previous = None
    for i in order:
        offer = scene.offers[i]
        require(len(offer) in (1, 2) and offer == tuple(range(offer[0], offer[-1] + 1)),
                "nonconsecutive donors")
        if previous is not None:
            require(previous[-1] <= offer[0], "donor incidence is not a path forest")
        overlap = previous is not None and previous[-1] == offer[0]
        if mode == "strict":
            if i in strict:
                require(overlap and runs[-1][-1] + 1 == i, "invalid linked pair")
            overlap = i in strict
        elif mode == "adjacent":
            overlap = overlap and runs[-1][-1] + 1 == i
        else:
            require(mode == "unlimited", "unknown donor permission")
        if not overlap:
            runs.append([])
        runs[-1].append(i)
        previous = offer
    if mode == "unlimited":
        require(len(order) - len(runs) == sum(n == 2 for n in uses.values()), "missing shared donor")
    return runs


def minimum_difference(scene, runs, ratio, descriptor=REFERENCE):
    """Linear certificate. Minimize denominator × donor bytes minus numerator × displaced bytes."""
    minimum = None
    for run in runs:
        previous = None
        for rank in run:
            offered = scene.offers[rank]
            donor = sum(scene.donors[j] for j in offered)
            reward = scene.primary[rank] - descriptor
            score = ratio.denominator * donor - ratio.numerator * reward
            if previous is not None:
                score += min(0, previous - ratio.denominator * scene.donors[offered[0]])
            minimum = score if minimum is None else min(minimum, score)
            previous = score
    return minimum


def intervals(scene, runs):
    """Independently take the union of every connected subpath and charge each physical donor once."""
    for run in runs:
        for start in range(len(run)):
            paid = set()
            replaced = donor = 0
            for end in range(start, len(run)):
                rank = run[end]
                replaced += scene.primary[rank] - REFERENCE
                for j in scene.offers[rank]:
                    if j not in paid:
                        paid.add(j)
                        donor += scene.donors[j]
                yield donor, replaced, run, start, end + 1


def contiguous(run, scatter):
    return all(i + 1 == j and scatter[i] + 1 == scatter[j] for i, j in zip(run, run[1:]))


def summarize(scene, profile, mode):
    runs = paths(scene, profile, mode)
    require(bool(runs), "no offers to certify")
    lowest = ratio = witness = free = free_witness = None
    free_wins = free_ties = 0
    count = exceptional = maximum = tied = 0
    winners = []
    for donor, replaced, run, start, end in intervals(scene, runs):
        count += 1
        difference = donor - replaced
        maximum = max(maximum, replaced)
        exceptional += difference < PRICE_MAX
        tied += difference == 0
        local = replaced + REFERENCE * (end - start)
        free_wins += donor < local
        free_ties += donor == local
        if free is None or donor * free.denominator < local * free.numerator:
            free = Fraction(donor, local)
            free_witness = dict(first=run[start], last=run[end - 1], count=end - start, donor=donor, local=local)
        if ratio is None or donor * ratio.denominator < replaced * ratio.numerator:
            ratio = Fraction(donor, replaced)
            witness = dict(path=run[start:end], donor=donor, replaced=replaced)
        if lowest is None or difference < lowest["deficit"]:
            lowest = dict(path=run[start:end], deficit=difference, donor=donor, replaced=replaced)
        if difference < 0:
            winners.append(dict(path=run[start:end], donor=donor, replaced=replaced))
    require(minimum_difference(scene, runs, ratio) == minimum_difference(scene, runs, free, 0) == 0 and
            minimum_difference(scene, runs, Fraction(1)) == lowest["deficit"], "invalid path certificate")
    ordered = all(contiguous(run, profile["scatter"]) for run in runs)
    maximum_count = max(map(len, runs))
    # A short component meets at most two longest-prefix primary groups. Restoring it adds ≤1 group.
    short = maximum_count * REFERENCE < READ_CAP - FRAME_MAX + 1 and maximum <= READ_CAP - 3 * (FRAME_MAX - 1)
    coupled = ordered and short and exceptional <= 1 and lowest["deficit"] > 0
    return dict(paths=len(runs), maximum_chain=maximum_count, intervals=count,
                ratio=[ratio.numerator, ratio.denominator], witness=witness, minimum=lowest,
                free=dict(ratio=[free.numerator, free.denominator], witness=free_witness, tied=free_ties, wins=free_wins),
                tied=tied, winners=winners, below_price_max=exceptional, maximum_displaced=maximum,
                contiguous=ordered, short=short, price_certificate=coupled)


def certify(scene, profile):
    require(all(REFERENCE < width <= FRAME_MAX for width in scene.primary), "unsupported local width")
    require(MAX_GROUP * (FRAME_MAX - REFERENCE) <= READ_CAP - 2 * (FRAME_MAX - 1),
            "a primary group could need more extra reads than donor batches")
    permissions = {mode: summarize(scene, profile, mode) for mode in ("strict", "adjacent", "unlimited")}
    return dict(cap=READ_CAP, frame_max=FRAME_MAX, group=MAX_GROUP, price_max=PRICE_MAX,
                strict_deficit=permissions["strict"]["minimum"]["deficit"] > 0, permissions=permissions)
