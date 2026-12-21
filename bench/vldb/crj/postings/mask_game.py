"""Minimax excess-location games, with and without charged sign words."""
from functools import cache
import json

from .chunk_model import estimate as incumbent
from .mask_model import obstruction, policy


def game(p, q, cap):
    """One unknown heavy label. Actions may inspect any unresolved label."""
    @cache
    def play(positives, negatives):
        spent = p+q-positives.bit_count()-negatives
        if spent > cap:
            return None
        # A class has been exhausted. All remaining possible heavy labels
        # now imply the same sign. The earliest missing positive has the
        # least incumbent cost, hence produces the largest regret.
        if not positives:
            return spent-p, -p
        if not negatives:
            i = (positives & -positives).bit_length()
            return spent-i, -(i-1)

        def actions():
            # Each choice branches between finding the heavy label now
            # and observing another singleton. Negative labels have a
            # common incumbent deadline and are interchangeable.
            yield p, play(positives, negatives-1)
            for rank in range(p):
                bit = 1 << rank
                if positives & bit:
                    yield rank+1, play(positives ^ bit, negatives)

        feasible = ((max(spent+1-deadline, miss[0]), miss[1])
                    for deadline, miss in actions() if miss is not None)
        return min(feasible, default=None)

    result = play((1 << p)-1, q)
    return None if result is None else (result[0], -result[1])


def charged(m, exhaustive):
    """Check charged regret by moving the excess, keeping weight-free signs fixed."""
    p, q = 31*m//2, 29*m//2
    n = 32*m+4*m//3+1
    low = 32*m+2*((n+31)//32)+4*p
    cap = 114*low//565 - 4*m
    if cap < q:
        raise AssertionError("no feasible negative completion")
    protected = p if cap >= p else cap-q
    # Derive the old positive order from the independently planted signs.
    positives = [i for i, x in enumerate(obstruction(m, 1)) if x > 0]
    if len(positives) != p:
        raise AssertionError("positive label count")
    critical = positives[protected] if protected < p else positives[0]
    optimum = q-1+m-(critical//32+1) if protected < p else 0
    placements = (i for i in range(32*m) if i % 32 not in (0, 31)) if exhaustive else (
        1, 30, critical, 32*m-17, 32*m-2,
    )
    records = []
    for heavy in placements:
        weights = obstruction(m, heavy)
        _, old = incumbent(weights, "certified")
        _, new = policy(weights, "mask-interleave")
        if new["oracle"] != old["oracle"] or 565*new["total"] > 679*old["oracle"]:
            raise AssertionError("wrong comparator or ratio")
        records.append((new["total"]-old["total"], heavy))
    regret = max(r for r, _ in records)
    if regret != optimum or (optimum, critical) not in records:
        raise AssertionError("witness failed to attain the charged lower bound")
    return dict(m=m, labels=32*m, placements=len(records), exhaustive=exhaustive,
                cap=cap, protected=protected, critical_offset=critical, charged_regret=regret)


def audit(limit=9):
    checked = impossible = 0
    for p in range(2, limit+1):
        for q in range(1, p):
            for cap in range(p+2):
                observed = game(p, q, cap)
                expected = None if cap < q else (q-1, cap-q) if cap < p else (0, p)
                if observed != expected:
                    raise AssertionError((p, q, cap, observed, expected))
                checked += 1
                impossible += observed is None
    samples = [charged(m, m <= 8) for m in (2, 4, 6, 8, 16, 32, 64, 256)]
    return dict(positive_limit=limit, games=checked, infeasible=impossible, charged=samples)


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
