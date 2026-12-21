"""Post-registration lower bound with a differing final probe only."""
from fractions import Fraction

from . import tentative as plan

DENSE, SMALL = 549, 513
BASE, N = 528, 256
CHARGE, BYTES = DENSE*48, N*(32+8)
HEADER = ("late",*plan.HEADER[5:],"valid")


def predicted():
    for late in (0,36):
        for mode in plan.MODES:
            row = list(plan.predict("risk",N,SMALL,late,"back",mode))
            # Use one hit of fanout 36 in the last record instead of
            # 36 single hits. The first probe reads through record 256
            # even though it unwinds after emitting just 15 private rows.
            if late and mode in ("tentative","price1"):
                row[-6:-3] = [2*N,BYTES,BYTES]
            yield late,mode,*row,1


def equalizer(weight):
    heavy = weight*BYTES
    probability = Fraction(CHARGE, CHARGE+heavy)
    regret = heavy*probability
    if CHARGE*(1-probability) != regret:
        raise ValueError("unequal worst-case costs")
    return probability, regret


def verify():
    # Enumerate every terminal capacity allowed by the resident charge.
    slots, net, *_ = plan.prefix("risk",N,SMALL)
    if slots != BASE or plan.reach(net,BASE) != BASE:
        raise ValueError("the old slots unexpectedly have room")
    capacities = range(SMALL,plan.TOTAL//72+1)
    affordable = lambda c: max(72*c, 72*BASE, 48*(BASE+c)+24*SMALL) <= plan.TOTAL
    if min(c for c in capacities if plan.reach(net,c)>=DENSE) != DENSE:
        raise ValueError("cheaper terminal witness")
    if max(c for c in capacities if affordable(c)) != DENSE:
        raise ValueError("wrong transaction ceiling")
    # Every forward-only decision sequence maps to one of two classes
    # at the last record. Already able to finish, or obliged to pay a
    # second full read on dense. Check the mixed lower bound against
    # every pre-reveal capacity and each supported integer price.
    checks = 0
    for weight in range(256):
        prob, optimum = equalizer(weight)
        for c in capacities:
            dense = plan.reach(net,c)>=DENSE
            small_cost = 48*c if dense else 0
            dense_regret = 0 if dense else weight*BYTES
            if (1-prob)*small_cost+prob*dense_regret < optimum:
                raise ValueError("an adversarial distribution fell short")
            checks += 1
        if max((1-prob)*CHARGE, prob*weight*BYTES) != optimum:
            raise ValueError("policy mixture failed to attain bound")
    return dict(charge=CHARGE, repeated_bytes=BYTES, capacities=len(capacities),
                checks=checks, equalizers={w: list(map(str,equalizer(w))) for w in (0,1,4)})
