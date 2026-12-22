"""Measure logical overhead of the exact forecast-free local comparison."""
from collections import Counter
from fractions import Fraction
from itertools import product
import json

from .lifetime_exposure import _cases, _binary, _sorted
from .lifetime_offer_checks import verify
from .lifetime_offer_paths import priced
from .lifetime_offers import ReleaseOrders
from .lifetime_sparse import Demand, Profile, run


def choose(profile):
    orders = ReleaseOrders(profile.support)
    observations = {}
    live = peak = 0
    upper = Fraction(1)
    stats = Counter()
    while len(observations) < len(orders.cells):
        prices = orders.tolls(observations)
        item = min(prices, key=lambda p: (prices[p].ratio, p))
        if min(prices) != item:
            stats.update(out_of_order=1)
        stats.update(decisions=1, quotes=len(prices))
        upper = max(upper, prices[item].ratio)
        observations[item] = profile.pay(*item)[:4]
        live += sum(profile.steps[item])
        peak = max(peak, live)
        live -= profile.ends[item]
    stats.update(orders.stats)
    return peak, upper, observations, stats


def panel(cases):
    totals = Counter()
    worst = None
    max_width = 0
    for profile, h in cases:
        p = profile.oracle()
        base = run(profile.support, profile.pay, 0)["actual"]
        peak, upper, observations, stats = choose(profile)
        max_width = max(max_width, stats.pop("max_width"))
        totals.update(stats)
        totals.update(cases=1, peak=peak, base=base, opt=p,
                      win=int(peak < base), lost=int(peak > base),
                      unsafe=int(upper > 2), violation=int(peak > 2*p))
        if peak > upper*p:
            raise ArithmeticError("local upper price broken")
        ratio = Fraction(peak, p) if p else Fraction(1)
        if worst is None or ratio > worst[0]:
            worst = ratio, profile, h, observations, peak, p, upper
    ratio, profile, h, observations, peak, p, upper = worst
    witness = [[*cell, *fees] for cell, fees in observations.items()]
    return dict(stats=totals, max_width=max_width, ratio=str(ratio), peak=peak, opt=p,
                upper=str(upper), h=h, strategy=witness)


def trap(k):
    d = Demand(3, 4, (p for p in product(range(3), range(4)) if p != (2, 2)))
    fees = dict.fromkeys(d.positions(), (0, 0))
    fees.update({(0, 1): (0, 1), (0, 2): (0, k), (0, 3): (k, 0), (2, 0): (k+1, 0)})
    profile = Profile(d, fees, ((0,)*3, (0,)*4))
    return profile, 2


if __name__ == "__main__":
    report = dict(exhaustive=verify(), trap=panel([trap(32_768)]),
                  small=panel(_cases()), ordered=panel(_sorted()), binary=panel(_binary()),
                  weighted=[priced(i, i**3) for i in (2, 3, 4, 8, 16)])
    print(json.dumps(report, indent=2))
