"""A strict separation by one adaptive swap inside a single sign word."""
from dataclasses import dataclass
from fractions import Fraction as F

from .group_split import prefix_pair


@dataclass(frozen=True)
class Perturbation:
    excess: int
    ordered: F
    bound: F
    t: int
    epsilon: F
    prefix: tuple
    bridge: F

    def attempts(self, allocation):
        """Generate the strategy's actual candidate orders with exact probabilities."""
        for r, mass in enumerate(self.prefix):
            if mass:
                yield mass, tuple(range(r))
        # A visits rank t before t-1. B may stop after rank t-1.
        # C visits all remaining candidates through s+1, skipping t.
        s = len(self.prefix)-1
        t, e = self.t, self.excess
        y = allocation[t-1]
        rest = e-sum(allocation[:t-1])
        first = tuple(range(t-2))+(t-1,)
        second = tuple(range(t-1))
        for order, next_id, stop in ((first, t-2, F(e-y, e-1) if y else 0),
                                    (second, t-1, F(max(rest-1, 0), e-1))):
            if stop:
                yield self.epsilon*stop, order
            if stop < 1:
                yield self.epsilon*(1-stop), order+(next_id,)
        yield self.bridge, second+tuple(range(t, s+1))


def strategy(game, excess):
    """Insert the three adaptive moves and rebalance the remaining prefix probabilities."""
    s = game.s
    baseline, policy, dual = prefix_pair(game)
    if excess <= s or s < 2 or min(policy) <= 0:
        raise ValueError("need enough excess and strictly positive prefix probabilities")
    labels = list(game.labels())[:s+1]
    base = game.cap-s
    h = [base-a for _, _, a in labels]
    t = s
    if game.charged:
        while t >= 2 and labels[t-2][0] != labels[t-1][0]:
            t -= 1
    if t < 2:
        raise ValueError("need at least two incumbent probes inside one word")
    r = s-t
    local, final = h[t-1], h[-1]
    delta = F(1, excess-1)
    c = (1+delta)/final
    # Change in the row bound per unit of perturbation, relative to
    # an equal mass of prefixes of length t.
    d = [0]*(t-2)+[1, local-1+(local+r)*c]+[-1-delta+r*c]*(r+1)
    gap = -sum(x*y for x, y in zip(d, dual, strict=True))
    formula = delta-F(local, (local-1)**2)-c*(r+1)*local/(local-1)
    if gap != formula*sum(dual[t:]) or gap <= 0:
        raise ValueError("the proposed switch has no strict improvement")
    # Differentiate adjacent expected-loss equalities, then take the
    # largest step keeping every residual prefix mass nonnegative.
    slopes = [F(0)]*(s+1)
    for k in reversed(range(s)):
        slopes[k] = ((h[k+1]-1)*slopes[k+1]+d[k+1]-d[k])/h[k]
    change = [slopes[0], *(v-u for u, v in zip(slopes, slopes[1:]))]
    change[t] -= 2+c
    step = min(x/-m for x, m in zip(policy, change, strict=True) if m < 0)
    remaining = tuple(x+step*m for x, m in zip(policy, change, strict=True))
    if min(remaining) < 0 or step <= 0 or sum(remaining)+step*(2+c) != 1:
        raise AssertionError("invalid mixture weights")
    bound = baseline-step*gap
    for i, (g, b, a) in enumerate(labels, 1):
        row = [base+j-b if j < i else a-game.charged*g for j in range(s+1)]
        fixed = sum(y*w for y, w in zip(row, remaining, strict=True))
        if fixed+step*((2+c)*row[t]+d[i-1]) != bound:
            raise AssertionError("the adjusted upper bounds did not equalize")
    if step*(1+delta) > 1 or bound < 0:
        raise AssertionError("later supports or mandatory hits could dominate")
    return Perturbation(excess, baseline, bound, t, step, remaining, c*step)
