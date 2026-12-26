"""Evaluate both complete-input controls and the finite trial policies."""
from dataclasses import asdict
from fractions import Fraction as F
from math import isqrt

from ..postings.model import Prices, run as existing
from .exact import reveal
from .game import Arena, completion, ratios, thresholds
from .policy import run


def average(trials, reverse_share, field):
    reverse = getattr(trials[0], field)
    forward = F(sum(getattr(t, field) for t in trials[1:]), len(trials) - 1)
    return reverse_share * reverse + (1 - reverse_share) * forward


def measure(family, arena=Arena(), limits=()):
    """All alternative positions and all cyclic starts, no Monte Carlo sampling."""
    n = family.n
    claim = ratios(family)
    benchmark = {"events": Prices(alpha=0, beta=1), "cells": Prices(),
                 "weighted": Prices(alpha=1 + isqrt(n - 1), beta=1)}
    worst = {name: F(0) for name in (*benchmark, "reverse_trial", "forward_trial", "mixture")}
    success = {k: F(1) for k in limits}
    starts = (None, *range(n))
    for fault in starts:
        graph, rows = family.instance(fault)
        evidence = reveal(graph, rows)
        e, u = evidence.events, evidence.cells

        def update(label, events, cells):
            worst[label] = max(worst[label], F(events, e), F(cells, u))

        for name, prices in benchmark.items():
            result = existing(graph, rows, True, False, meeting=True, advance=True, prices=prices)
            if result.answers != dict.fromkeys(rows, False):
                raise ArithmeticError("unexpected positive or omitted pair")
            update(name, result.events, result.stats()["items"])
        runs = [run(family, graph, rows, start) for start in starts]
        if not all(t.complete for t in runs):
            raise ArithmeticError("unbounded trial refused")
        update("reverse_trial", runs[0].events, runs[0].cells)
        update("forward_trial", runs[1].events, runs[1].cells)
        update("mixture", *(average(runs, claim.reverse_probability, k) for k in ("events", "cells")))
        for limit in limits:
            tries = [run(family, graph, rows, start, arena, limit) for start in starts]
            if any(arena.cost(t.events, t.cells) > limit for t in tries):
                raise ArithmeticError("reservation cap exceeded")
            p = completion(family, arena, limit).forward_probability
            success[limit] = min(success[limit], average(tries, 1 - p, "complete"))
    if (worst["mixture"] != claim.randomized
            or min(worst["reverse_trial"], worst["forward_trial"]) != claim.deterministic
            or any(value != completion(family, arena, k).success for k, value in success.items())):
        raise ArithmeticError("finite trial outcomes differ from the game value")
    return dict(family=asdict(family), expected=asdict(claim), measured=worst,
                arena=asdict(arena), capacities=asdict(thresholds(family, arena)), successes=success)
