"""Two hidden futures with a common eligible prefix and a sharp local decision."""
from fractions import Fraction
from math import isqrt

from .lifetime_sparse import Demand, Profile, run


def _offer(k, width, alternative):
    last = width+1
    rows = [range(last+1), (0, 1, last), (0, 1, last), range(last)]
    d = Demand(4, last+1, ((i, j) for i in range(4) for j in rows[i]))
    fees = {p: (0, 0) for p in d.positions()}
    for j in range(1, last):
        fees[0, j] = 0, 1
    fees[3, 0] = k, 0
    if alternative:
        fees[0, last] = fees[1, 1] = fees[2, 1] = k, 0
    else:
        fees[0, last] = k+1, 0
    return Profile(d, fees, ((0,)*4, (0,)*(last+1)))


def _schedule(p, tie, score):
    prefix = []

    def reveal(i, j):
        payload = p.pay(i, j)
        prefix.append(((i, j), payload))
        return payload

    run(p.support, reveal, tie, score=score)
    return prefix


def _commit(p, order):
    current = peak = 0
    d = p.support
    r, c = [0]*len(d.rows), [0]*len(d.cols)
    for i, j in order:
        if d.rows[i][r[i]] != j or d.cols[j][c[j]] != i:
            raise ArithmeticError("illegal continuation")
        r[i] += 1
        c[j] += 1
        current += sum(p.steps[i, j])
        peak = max(peak, current)
        current -= p.ends[i, j]
    if current or len(order) != len(p.steps):
        raise ArithmeticError("unfinished continuation")
    return peak


def _suffix_exact(p, seen, expenses):
    """All continuations of a supplied ordered prefix, used only for tiny prices."""
    d = p.support
    live, peak = expenses
    if len(seen) == len(p.steps):
        return peak
    answers = []
    for i, j in p.steps.keys()-seen:
        if (any((i, x) not in seen for x in d.rows[i] if x < j)
                or any((x, j) not in seen for x in d.cols[j] if x < i)):
            continue
        current = live+sum(p.steps[i, j])
        after = current-p.ends[i, j], max(peak, current)
        answers.append(_suffix_exact(p, seen | {(i, j)}, after))
    return min(answers)


def local(k, score):
    width = isqrt(2*k*k)-k
    if width < 2:
        raise ValueError("at least two unit columns")
    last = width+1
    terminal, middle = (0, last), (1, 1)
    a, b = [_offer(k, width, variant) for variant in (False, True)]
    state = {(0, j) for j in range(last)} | {(i, 0) for i in range(1, 4)}
    for tie in (0, 1):
        t, u = [_schedule(p, tie, score) for p in (a, b)]
        if t[:len(state)] != u[:len(state)] or t[len(state)][0] != u[len(state)][0]:
            raise ArithmeticError("not a common observed prefix")
        prefix = [x[0] for x in t[:len(state)]]
        if set(prefix) != state or t[len(state)][0] != terminal:
            raise ArithmeticError("unreachable common cut")
    tail = [(3, j) for j in range(1, last)]
    end = [(1, last), (2, 1), (2, last)]
    straight = [terminal, middle]+end+tail
    matrix = []
    for i, p in enumerate((a, b)):
        vertical = ([middle, terminal]+end+tail if i
                    else [middle, (2, 1)]+tail+[terminal, (1, last), (2, last)])
        row = []
        for suffix in (straight, vertical):
            charged = _commit(p, prefix+suffix)
            if k <= 32:
                start = suffix[0]
                fee = k+width+sum(p.steps[start])
                exact = _suffix_exact(p, state | {start}, (fee-p.ends[start], fee))
                if charged != exact:
                    raise ArithmeticError("conditional offer")
            row.append(charged)
        matrix.append(row)
    if matrix != [[2*k+width+1, k+width], [2*k+width, 3*k+width]]:
        raise ArithmeticError("continuation matrix")
    prices = k+1, k+width
    if k <= 32 and (a.oracle(), b.oracle()) != prices:
        raise ArithmeticError("offline price")
    game = [[Fraction(x, y) for x in row] for row, y in zip(matrix, prices, strict=True)]
    (at, am), (bt, bm) = game
    p = (bm-am)/(at-am+bm-bt)
    q = Fraction(k, 2*k+width)
    value = 2-Fraction(k+width, (k+1)*(2*k+width))
    if (not 0 <= p <= 1 or p*at+(1-p)*am != value or p*bt+(1-p)*bm != value
            or q*at+(1-q)*bt != value or q*am+(1-q)*bm != value):
        raise ArithmeticError("dual price")
    return dict(matrix=matrix, opt=prices, deterministic=str(min(max(at, bt), max(am, bm))),
                randomized=str(value), terminal_weight=str(p), adversary_weight=str(q))
