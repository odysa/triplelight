"""Price immutable event and item traces, retaining every exact tie and exception."""
from fractions import Fraction

PRICES = (1, 4, 16)


def interval(arm, queries):
    """Intersect every constraint E_arm + price * I_arm <= E_other + price * I_other."""
    lower, upper = Fraction(), None
    first, last = None, None
    for key, alternatives in queries.items():
        events, items = alternatives[arm]
        for other, (e, i) in alternatives.items():
            denom = items - i
            if not denom:
                if events > e:
                    return None
                continue
            value = Fraction(e - events, denom)
            if denom > 0 and (upper is None or value < upper):
                upper, last = value, [key, other]
            if denom < 0 and value > lower:
                lower, first = value, [key, other]
    if upper is not None and upper < lower:
        return None
    return dict(lower=lower.as_integer_ratio(), upper=upper.as_integer_ratio() if upper is not None else None,
                lower_witness=first, upper_witness=last)


def envelope(queries):
    """Report both one policy for the whole cohort and a separate minimum for every query."""
    if not queries:
        return None
    arms = list(next(iter(queries.values())))
    if not arms or not all(list(q) == arms for q in queries.values()):
        raise ValueError("incomplete alternatives")
    if not all(len(values) == 2 and all(type(n) is int and n >= 0 for n in values)
               for q in queries.values() for values in q.values()):
        raise ValueError("invalid event or item count")
    totals = {a: [sum(q[a][j] for q in queries.values()) for j in (0, 1)] for a in arms}
    at_price = {}
    for p in PRICES:
        costs = {a: e + p * i for a, (e, i) in totals.items()}
        per = {k: min(e + p * i for e, i in q.values()) for k, q in queries.items()}
        losses = {a: [k for k, q in queries.items() if q[a][0] + p * q[a][1] > per[k]] for a in arms}
        winners = {k: [a for a in arms if k not in losses[a]] for k in queries}
        at_price[str(p)] = dict(cost=costs, best_fixed=min(costs.values()), best_per_query=sum(per.values()),
                                best_fixed_arms=[a for a in arms if costs[a] == min(costs.values())],
                                ties={k: v for k, v in winners.items() if len(v) > 1}, strictly_above_minimum=losses)
    return dict(events_items=queries, totals=totals, at_price=at_price,
                best_per_query={k: {a: interval(a, {k: q}) for a in arms} for k, q in queries.items()},
                best_total={a: interval(a, {"total": totals}) for a in arms},
                best_every_query={a: interval(a, queries) for a in arms})


def tuning(queries, model):
    """Vary the optimizer's knob with the evaluation price held fixed."""
    if not queries:
        return None
    arms = [f"weighted{p}-{model}" for p in PRICES]
    values = {k: [q[a] for a in arms] for k, q in queries.items()}
    metrics = {"events": lambda e, i: e, "items": lambda e, i: i}
    for p in PRICES:
        metrics[f"cost_at_{p}"] = lambda e, i, price=p: e + price * i
    result = {}
    for metric, measure in metrics.items():
        by_query = {k: [measure(*pair) for pair in rows] for k, rows in values.items()}
        totals = list(map(sum, zip(*by_query.values())))
        result[metric] = dict(
            totals=totals,
            tied_steps={k: v for k, v in by_query.items() if v[0] == v[1] or v[1] == v[2]},
            nonmonotone={k: v for k, v in by_query.items() if (v[1] - v[0]) * (v[2] - v[1]) < 0},
        )
    return dict(policies=arms, metrics=result)
