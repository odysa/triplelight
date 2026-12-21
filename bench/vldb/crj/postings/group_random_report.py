"""Exact game values and phase policies for charged row replay. No query timing data."""
from fractions import Fraction as F
import json

from . import group_locations, group_random as game, group_split as split
from .group_basis import certificate

DIRECTORY = group_locations.DIRECTORY.parent / "sign-random"


def panel(m, charged=True):
    """Use the corresponding measured distribution at 24 and 28 groups."""
    if m <= 0 or m % 2:
        raise ValueError("need a positive even group count")
    if m in group_locations.PANEL.sizes:
        counts, _, _, _, s = group_locations.parameters(m)
    else:
        counts = (16,)*(m//2)+(15,)*(m//2)
        n = 32*m+4*m//3+1
        low = 94*m+2*((n+31)//32)
        s = 114*low//565-4*m-29*m//2
    return game.Game(30, counts, s, charged)


def exact_probe_value(instance):
    return max(F(t*(2*instance.q-t-1), 2*(instance.s+t))
               for t in range(1, sum(instance.counts)-instance.s+1))


def triangle(instance):
    length = 4*len(instance.counts)
    return [F(2*instance.s*(length-i), length*(length+1)) for i in range(length)]


def assess(instance, law):
    distribution = list(law)
    regret, draw, size = game.review(instance, distribution)
    worst, rank = split.exposure(instance, distribution)
    return dict(regret=str(regret), max_draw=draw, outcomes=size, split_regret=str(worst), split_rank=rank)


def analysis(m, support):
    free, word = panel(m, False), panel(m, True)
    value, weights, inclusion = game.level(free)
    law = assess(free, game.systematic(inclusion, reverse=True))
    if F(law["regret"]) != value or value != game.dual(free, weights) or value != exact_probe_value(free):
        raise AssertionError("free probe value did not match both sides of the game")

    threshold, weights, inclusion = game.level(word)
    lower = game.dual(word, weights)
    target, cells = game.grid(word, threshold, bits=32)
    phase = assess(word, game.systematic(cells))
    if not threshold <= lower <= F(phase["regret"]) <= target:
        raise AssertionError("incompatible charged bounds")

    p = sum(word.counts)
    deterministic = word.q-1+m-list(word.labels())[word.s][0]
    result = dict(labels=32*m, incumbent=p, mandatory=word.q, allowance=word.s,
                  free_deterministic=word.q-1, free_exact=law, charged_deterministic=deterministic,
                  charged_cap=word.cap, level=str(threshold), priced_lower=str(lower), phase_32=phase)
    if m not in (24, 28):
        tri = assess(word, game.systematic(triangle(word)))
        if not lower <= F(tri["regret"]) <= word.cap-4*m-2 < deterministic:
            raise AssertionError("triangular distribution lost its charged guarantee")
        result["triangle"] = tri

    pure = game.pure_word(word, inclusion)
    if pure:
        result["one_word"] = assess(word, pure)
        if F(result["one_word"]["regret"]) != lower:
            raise AssertionError("one-word mixture is not exact")
    if support:
        bottom, top, worst, size, law = certificate(word, support)
        if not lower <= bottom == top <= F(phase["regret"]):
            raise AssertionError("proposed distribution is not a matching saddle point")
        exposure, rank = split.exposure(word, law)
        result["charged_exact"] = dict(regret=str(top), max_draw=worst, outcomes=size,
                                       split_regret=str(exposure), split_rank=rank)

    for name, instance in (("free_split", free), ("charged_split", word)):
        result[name] = str(split.proof(instance))
    if not F(result["charged_split"]) <= deterministic:
        raise AssertionError("prefix law should cover the deterministic control")
    return result


def report():
    certificates = (4, 6, 8, 10, 12, 14, 16, 24, 28, 32)
    support = json.loads((DIRECTORY / "orders.json").read_bytes())
    if set(support) != set(map(str, certificates)) or not all(support.values()):
        raise ValueError("missing or extraneous equilibrium support")
    cases = {str(m): analysis(m, support.get(str(m))) for m in (*certificates, 64, 128)}
    sparse = game.Game(30, (1, 0, 0, 19)+(17,)*28, 28, True)
    value, policy, _ = split.prefix_pair(sparse)
    pooled = [r for r, probability in enumerate(policy) if not probability]
    if pooled != [1] or split.proof(sparse) != value:
        raise AssertionError("sparse sign boundary failed to pool")
    return dict(exact_probes=len(cases), exact_charged=len(certificates), cases=cases,
                sparse=dict(counts=sparse.counts, s=sparse.s, pooled=pooled, regret=str(value)))


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
