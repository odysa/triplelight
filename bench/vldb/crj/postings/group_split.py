"""Exact regret when a fixed excess can be distributed over multiple hidden labels."""
from fractions import Fraction as F
from math import lcm


def prefix_pair(instance):
    """Return matching laws on incumbent prefix lengths and last occupied ranks."""
    s = instance.s
    base = instance.cap-s
    labels = list(instance.labels())[:s+1]
    earlier = [a-g*instance.charged for g, _, a in labels]
    h = [base-a for _, _, a in labels]
    if min(h) <= s:
        raise ValueError("need the final switching charge strictly above the allowance")
    # Equalize binding rows backward. A negative probability would
    # violate monotonicity. Pool that prefix with its predecessor and
    # carry the exact payoff slack into the next backward step.
    cumulative = [F(1)]*(s+1)
    slack = [F(0)]*(s+1)
    for k in reversed(range(s)):
        cap = slack[k+1]+earlier[k+1]-earlier[k]+(h[k+1]-1)*cumulative[k+1]
        cumulative[k] = min(cumulative[k+1], cap/h[k])
        slack[k] = cap-h[k]*cumulative[k]
    policy = [cumulative[0], *(y-x for x, y in zip(cumulative, cumulative[1:]))]
    active = [i for i, mass in enumerate(policy) if mass]
    # Adjacent active columns must have the same value. Put no
    # adversary mass on the rows skipped by the pooled probabilities.
    adversary = [F(0)]*s+[F(1)]
    total = F(1)
    for previous, i in reversed(list(zip(active, active[1:]))):
        gap = i-previous
        adversary[i-1] = gap*total/(h[i-1]-gap)
        total += adversary[i-1]
    adversary = [w/total for w in adversary]
    value = instance.cap-labels[-1][1]-sum(cumulative[:-1])
    for k, (_, b, _) in enumerate(labels):
        row = [base+r-b if r <= k else earlier[k] for r in range(s+1)]
        payoff = sum(w*y for w, y in zip(policy, row, strict=True))
        if payoff+slack[k] != value or slack[k] < 0 or slack[k]*adversary[k]:
            raise AssertionError("hidden support has a better response")
    for r in range(s+1):
        column = [base+r-b if r <= k else earlier[k] for k, (_, b, _) in enumerate(labels)]
        payoff = sum(w*y for w, y in zip(adversary, column, strict=True))
        if payoff < value or policy[r] and payoff != value:
            raise AssertionError("prefix policy has a better response")
    if not instance.charged and value != (instance.q-1)*F(instance.q-1, instance.q)**s:
        raise AssertionError("free-probe closed form changed")
    return value, policy, adversary


def exposure(instance, law):
    """Evaluate a precommitted policy on every canonical prefix placement.

    The last occupied rank fixes incumbent cost. Filling earlier labels too
    can only delay discovery. Beyond s+1, the completion cost already caps
    the loss below the first prefix guaranteed to miss.
    """
    s = instance.s
    labels = list(instance.labels())
    common = lcm(*(w.denominator for w, _ in law))
    regret = [0]*(s+1)
    for weight, order in law:
        units = int(weight*common)
        fallback = instance.cap-s+len(order)
        seen = {i: labels[i][2]+rank for rank, i in enumerate(order, 1)}
        last = 0
        for i, (_, b, _) in enumerate(labels[:s+1]):
            last = max(last, seen.get(i, fallback))
            regret[i] += units*(last-b)
    worst = max(regret)
    return F(worst, common), regret.index(worst)+1


def proof(instance):
    value, policy, _ = prefix_pair(instance)
    law = [(mass, tuple(range(r))) for r, mass in enumerate(policy) if mass]
    if exposure(instance, law)[0] != value:
        raise AssertionError("full-support placements disagree with the matrix")
    return value
