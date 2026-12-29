"""Descriptive matched comparisons for one complete panel. Durations stay exact integers."""

from fractions import Fraction
from itertools import combinations, product
from math import prod
from statistics import median

import protocol as p

SCALE = 1000000


def fixed(x):
    return f"{x//SCALE}.{x%SCALE:06d}"


def decimal(value):
    return fixed(int(value*SCALE + Fraction(1, 2)))


def geometric(values):
    """Round the n-th root of the exact product to six places, entirely with integers."""
    r, n = prod(values), len(values)
    target = r.numerator*SCALE**n
    lo, hi = 0, 1 << ((target.bit_length()+n-1)//n)
    while hi-lo > 1:
        mid = (lo+hi)//2
        if mid**n*r.denominator <= target:
            lo = mid
        else:
            hi = mid
    return fixed(lo + ((2*lo+1)**n*r.denominator <= target << n))


def rank(values):
    data = sorted(values)
    return {f"p{q}": data[(q*len(data)+99)//100-1] for q in (50, 95, 99)}


def assess(ratios):
    n = len(ratios)
    pairs = range(0, n, 2)
    return dict(n=n, ratios=list(map(decimal, ratios)), geometric_mean=geometric(ratios),
                median=decimal(median(ratios)), worst=decimal(max(ratios)),
                worst_block=ratios.index(max(ratios)), slower=sum(x > 1 for x in ratios),
                ties=ratios.count(1), mirrored=[geometric(ratios[i:i+2]) for i in pairs],
                omit_pair=[geometric(ratios[:i]+ratios[i+2:]) for i in pairs])


def compare(reg, calls, workers):
    """Each policy gets both positions relative to its control in every mirror pair."""
    panel = reg["panel"]
    blocks = range(reg["blocks"])
    arms = list(p.policies(panel, "stock" in reg["builds"]))
    obs = {(r["mode"], r["case"], r["turn"], r["arm"], r["block"]): r
           for r in calls if r["phase"] == "timed"}
    p.check(len(obs) == 18*len(arms)*len(blocks) and
            all(type(r["analysis_ns"]) is int and r["analysis_ns"] > 0 for r in obs.values()),
            "timing support")
    profiles, contrasts, interactions, pairs = [], [], [], []
    for mode, turn, case in product(p.MODES, ("first", "repeat"), (*p.PANELS[panel], "sum")):
        names = p.PANELS[panel] if case == "sum" else (case,)
        key = dict(mode=mode, turn=turn, case=case)
        times, positions = {}, {}
        for arm in arms:
            groups = [[obs[mode, name, turn, arm, b] for name in names] for b in blocks]
            api = [sum(r["analysis_ns"] for r in g) for g in groups]
            wall = [sum(r["wall_ns"] for r in g) for g in groups]
            times[arm] = api
            positions[arm] = [g[0]["position"] for g in groups]
            n = len(blocks)*len(names)
            profiles.append(dict(**key, arm=arm, requests=n, blocks=len(blocks), api_ns=rank(api),
                    wall_ns=rank(wall), api_qps=decimal(Fraction(n*10**9, sum(api))),
                    wall_qps=decimal(Fraction(n*10**9, sum(wall)))))

        for control, trial in combinations(arms, 2):
            x, y = times[trial], times[control]
            ratios = [Fraction(x[b], y[b]) for b in blocks]
            nameset = dict(**key, trial=trial, control=control)
            meta = dict(**nameset, **assess(ratios), pooled=decimal(Fraction(sum(x), sum(y))),
                        delta_ns=sum(x)-sum(y))
            if case != "sum":
                first = [positions[trial][b] < positions[control][b] for b in blocks]
                p.check(first.count(True)*2 == len(blocks), "order imbalance")
                meta.update(trial_first=geometric([ratios[b] for b in blocks if first[b]]),
                            control_first=geometric([ratios[b] for b in blocks if not first[b]]))
            contrasts.append(meta)
            for b in blocks:
                pairs.append(dict(**nameset, block=b, trial_ns=x[b], control_ns=y[b],
                                  ratio=decimal(ratios[b]), loss=int(x[b] > y[b])))
        if panel == "B":
            for step in ("linear", "gallop", "checked"):
                ratio = [Fraction(times["fence-"+step][b]*times["plain"][b],
                                  times["fence"][b]*times[step][b]) for b in blocks]
                interactions.append(dict(**key, step=step, **assess(ratio)))

        if panel == "D":
            for seed in ("ordered", "postings"):
                for step in ("checked", "gather"):
                    relative = [Fraction(times[seed+"-"+step][b]*times["ids"][b],
                                         times[seed][b]*times["ids-"+step][b]) for b in blocks]
                    interactions.append(dict(**key, step=step, seed=seed, **assess(relative)))

    processes = []
    for mode, case, arm in product(p.MODES, p.PANELS[panel], arms):
        group = [w for w in workers if w["phase"] == "timed"
                 and (w["mode"], w["case"], w["arm"]) == (mode, case, arm)]
        p.check(len(group) == len(blocks), "process support")
        process = dict(mode=mode, case=case, arm=arm, n=len(blocks))
        for k in ("open_ns", "elapsed_ns", "rss", "user_us", "kernel_us"):
            process[k] = rank([w[k] for w in group])
        process.update(max_rss=max(w["rss"] for w in group),
                       elapsed_qps=decimal(Fraction(2*len(group)*10**9, sum(w["elapsed_ns"] for w in group))))
        processes.append(process)
    return dict(profiles=profiles, contrasts=contrasts, interactions=interactions,
                processes=processes), pairs
