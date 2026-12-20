"""Finite verification on all 2×2 demands with prefix lengths in {0,1,2,3}."""
from collections import Counter
from functools import lru_cache
from itertools import permutations, product
import json

from ..oracle.cut import Certificate, minimum
from ..oracle.exhaustive import worst
from .oracles import Schedule

PAIRS = ((0, 0), (0, 1), (1, 0), (1, 1))
# A row permutation and a column permutation can send the first demand to (0,0).
ORDERS = tuple((0,) + p for p in permutations((1, 2, 3)))
TABLES = tuple((a, b, c, 0) for a, b, c in product(range(4), repeat=3) if a >= b >= c)
CERTS = {row: Certificate(tuple((i, y) for i, y in enumerate(row)
                                 if not i or y != row[i - 1])) for row in TABLES}

# Bit k refers to the kth vector in cost order. All 256 vectors are evaluated.
VECTORS = sorted(product(range(4), repeat=4), key=sum)
ALL = (1 << len(VECTORS)) - 1
COST = list(map(sum, VECTORS))


def _best(mask):
    if not mask:
        raise ArithmeticError("infeasible literal truth table")
    return COST[(mask & -mask).bit_length() - 1]


@lru_cache(None)
def _rules(s, t, row, x=3, y=3):
    return sum(1 << k for k, v in enumerate(VECTORS) if row[min(x, v[s])] <= min(y, v[t + 2]))


@lru_cache(None)
def _last(role, end):
    return sum(1 << k for k, v in enumerate(VECTORS) if end - 1 <= v[role] <= end)


@lru_cache(None)
def _branches(row, i, j, x, y, collect_r):
    """Directly buy an event, test and stop. No reliance on the eager recurrence."""
    def buy_first(open_r):
        a, b, p, q = i, j, x, y
        for reverse in (collect_r, not collect_r):
            if row[p] <= q:
                break
            if reverse:
                q += int(q < b)
            else:
                p += int(p < a)
        while row[p] > q:
            if (p, q) != (a, b):
                raise ArithmeticError("charged a new round before repayment")
            a, b = a + 1, b + 1
            for reverse in (open_r, not open_r):
                if reverse:
                    q += 1
                else:
                    p += 1
                if row[p] <= q:
                    break
        if a - p not in (0, 1) or b - q not in (0, 1):
            raise ArithmeticError("illegal lag")
        return a, b, p, q

    return buy_first(False), buy_first(True)


def _step(states, row, d, collect_r):
    next_states = {}
    s, t = d.source, d.target + 2
    i, j = d.x - d.rounds, d.y - d.rounds
    for paid in states:
        for x, y, p, q in _branches(row, i, j, paid[s], paid[t], collect_r):
            if (x, y) != (d.x, d.y):
                raise ArithmeticError("eager mismatch")
            new = list(paid)
            new[s], new[t] = p, q
            key = tuple(new)
            next_states[key] = next_states.get(key, 0) + states[paid]
    return next_states


def check_order(rows, order, opt):
    schedule = Schedule((*PAIRS[k], CERTS[rows[k]]) for k in order)
    plain = clipped = ALL
    paid_f = paid_r = any_order = {(0, 0, 0, 0): 1}
    rounds = pivots = states = 0
    ends = [0] * 4
    for d, k in zip(schedule.deadlines, order):
        row = rows[k]
        ends[d.source], ends[d.target + 2] = d.x, d.y
        plain &= _rules(d.source, d.target, row)
        clipped &= _rules(d.source, d.target, row, d.x, d.y)
        rounds += d.rounds
        pivots += bool(d.rounds)
        paid_f = _step(paid_f, row, d, False)
        paid_r = _step(paid_r, row, d, True)
        any_order = _step(any_order, row, d, False) | _step(any_order, row, d, True)
        states += len(any_order)
        # Any proper subset of K2,2 is a forest. The whole graph has rank 3.
        if rounds > _best(plain) or 2 * rounds - min(map(sum, any_order)) > min(pivots, 3):
            raise ArithmeticError("violated a prefix work or forest bound")

    terminal = clipped
    for i, z in enumerate(ends):
        terminal &= _last(i, z)
    lag, last = _best(clipped), _best(terminal)
    result = schedule.terminal()
    plan = result.plan
    wf = schedule.replay().cost
    wr = schedule.replay(first_reverse=True).cost
    if (wf != 2 * rounds - result.optional_r or wr != 2 * rounds - result.optional_f
            or wf + wr != 2 * rounds + last - result.matching or wf + wr > 3 * last):
        raise ArithmeticError("shared coin or matching identity failed")
    if sum(paid_f.values()) != 16:
        raise ArithmeticError("missing an opening sequence")
    # Each of the 16 fresh-bit strings is equally likely under this different policy.
    fresh = sum(sum(v) * n for v, n in paid_f.items())
    if (plan.cost != last or schedule.replay(advice=plan) != plan
            or last != min(map(sum, any_order))
            or last != min(map(sum, paid_f)) or last != min(map(sum, paid_r))
            or lag != schedule.clipped().cost or last != schedule.clipped(1).cost):
        raise ArithmeticError("offline or online optimum mismatch")
    high = max(map(sum, any_order))
    if not opt == _best(plain) <= lag <= last <= high <= 2 * rounds <= 2 * opt:
        raise ArithmeticError("violated comparison chain")
    return dict(order_classes=1, reachable_paid_states=states, rounds=rounds,
                opt=opt, arbitrary_lag=lag, terminal=last, worst_online=high,
                deadline_loss=opt < lag, one_event_loss=lag < last,
                opening_loss=last < high, unavoidable_saving=high < 2 * rounds,
                strict_chain=opt < lag < last < high < 2 * rounds,
                tight_positive=high == 2 * opt > 0, repayment_changes_states=paid_f.keys() != paid_r.keys(),
                static_forward=wf, static_reverse=wr, matching=result.matching,
                coin_optimal=wf + wr == 2 * last, coin_tight_positive=wf + wr == 3 * last > 0,
                fresh_sum_16=fresh, fresh_violates=fresh > 24 * last)


def run():
    result = {"thresholds": Counter(), "monotone": Counter()}
    for rows in product(TABLES, repeat=4):
        opt = minimum({pair: CERTS[row] for pair, row in zip(PAIRS, rows)}).cost
        eager_max, reached = worst(rows)
        if eager_max > 2 * opt:
            raise ArithmeticError(f"eager bound failed for {rows}")
        counts = Counter(instances=1, zero_opt=int(opt == 0), eager_states=reached,
                         eager_tight_positive=int(eager_max == 2 * opt > 0))
        for order in ORDERS:
            try:
                counts.update(check_order(rows, order, opt))
            except Exception as exc:
                raise ArithmeticError(f"rows={rows}, order={order}") from exc
        result["monotone"].update(counts)
        if all(len(CERTS[row].points) <= 2 for row in rows):
            result["thresholds"].update(counts)

    for name, n, states in (("thresholds", 10_000, 178_058), ("monotone", 160_000, 3_530_026)):
        r = result[name]
        if (r["instances"], r["order_classes"], r["eager_states"], r["zero_opt"]) != (n, 6 * n, states, 1):
            raise ArithmeticError(f"unexpected census for {name}")
    return {"vectors_per_instance": len(VECTORS), "orders_per_class": 4, **result}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
