"""Close exposed labels and select among active groups with rational rates."""
from dataclasses import dataclass
from fractions import Fraction
from math import isqrt

from ..core import factors
from ...factor_span import require


@dataclass(frozen=True)
class State:
    exposed: frozenset
    positive: frozenset
    dead: frozenset
    claimed: frozenset
    unresolved: frozenset
    answers: dict


def close(graph, exposed, read):
    """An exposure is implemented by all covered products, including every new purchase."""
    require(graph.centers <= exposed <= graph.prices.keys(), "invalid initial purchase")
    history = {}
    while True:
        for k, row in graph.rows.items():
            if k not in history and row <= exposed:
                n = read(k)
                require(type(n) is int and n >= 0, "missing or invalid scalar")
                history[k] = n
        require(factors(graph.rows[k] for k in history) == exposed, "infeasible purchase")
        positive = factors(graph.rows[k] for k, v in history.items() if v)
        neighbors = factors(graph.neighbors[v] for v in positive & graph.centers)
        claimed = neighbors & graph.outside
        if claimed <= exposed:
            break
        exposed |= claimed
    dead = set()
    for k, value in history.items():
        if value:
            continue
        rest = graph.rows[k] - positive
        require(rest, "inconsistent observed signs")
        if len(rest) == 1:
            dead.update(rest & graph.centers)
    unresolved = frozenset(v for v in graph.outside - exposed if graph.neighbors[v] - dead)
    return State(exposed, positive, frozenset(dead), claimed, unresolved, history)


def transitions(graph, state):
    """Scores retain paid factors until a known positive center claims them."""
    active = {b: (group & state.unresolved, graph.cost(group - state.claimed))
              for b, group in graph.groups.items() if group & state.unresolved}
    require(factors(s for s, _ in active.values()) == state.unresolved, "lost candidate")
    return active


def predictions(graph, state):
    require(not state.unresolved, "unsettled labels")
    return {k: state.answers.get(k, 0) for k in graph.rows}


def tuned(graph):
    """Nearest p*64 by integer comparisons, half a unit upward."""
    n = len(graph.prices)
    high = max(graph.prices.values())
    low = min(graph.prices.values())
    if n * low < high:
        # p = 4κ/(n+2κ)
        denom = n * low + 2 * high
        return (512 * high + denom) // (2 * denom)
    # p = 2(1+λ)/(1+2λ). Compare p with (2q+1)/128 by squaring positive sides.
    return 64 + sum((255 - 2*q)**2 * high >= (4*q - 254)**2 * n * low for q in range(64, 128))


def rate(price, exponent):
    """Inverse power for p=exponent/64, rounding the denominator up at 16 bits."""
    require(type(price) is int and price > 0 and type(exponent) is int and 64 <= exponent <= 128,
            "invalid power")
    if exponent % 64 == 0:
        return Fraction(1, price ** (exponent // 64))
    # Floor the 64th root of 2^1024 * price^exponent minus one, then add one.
    x = (price ** exponent << 1024) - 1
    for _ in range(6):
        x = isqrt(x)
    return Fraction(1 << 16, x + 1)


def chances(active, exponent):
    require(active, "empty action list")
    if exponent is None:
        b = min(active, key=lambda k: (active[k][1], k))
        return {b: Fraction(1)}
    weights = {b: rate(d, exponent) for b, (_, d) in active.items()}
    total = sum(weights.values())
    return {b: v / total for b, v in weights.items()}


def purchase(graph, read, *, exponent=None, draw=None):
    """Online policy. Supply draw(total) uniform over range(total) when randomized."""
    from math import lcm

    history = {}

    def request(k):
        if k not in history:
            history[k] = read(k)
        return history[k]

    exposed = graph.centers
    while True:
        state = close(graph, exposed, request)
        if not state.unresolved:
            return predictions(graph, state)
        moves = transitions(graph, state)
        probabilities = chances(moves, exponent)
        total = lcm(*(p.denominator for p in probabilities.values()))
        ix = 0 if total == 1 else draw(total)
        require(type(ix) is int and 0 <= ix < total, "invalid random draw")
        for b, p in probabilities.items():
            ix -= p.numerator * (total // p.denominator)
            if ix < 0:
                exposed = state.exposed | moves[b][0]
                break
