"""Exact probability laws for physical posting passes. No latency pricing."""

from fractions import Fraction as F


def payoff(q, raw, gated, barrier):
    """Vertices attaining all relevant inequalities. Arms sum to one."""
    if min(raw, gated, barrier) < 0 or raw + gated + barrier != 1 or q < 1:
        raise ValueError("illegal probability law")
    if q == 1:
        return {"one": F(1)}
    rows = dict(fan=(q, q, 2), chain=(1, 1, q), reverse=(q, 1, 1))
    if q >= 3:
        rows.update(split=(2, q - 1, q), earliest=(q - 1, 1, q))
    return {tag: (raw * f + gated * a + barrier * c) / min(f, a, c) for tag, (f, a, c) in rows.items()}


def probabilities(q, committed):
    """F, A, C in order. Committed means seed closure has already been applied."""
    if q < 1:
        raise ValueError("empty batch")
    if q <= 2:
        return F(0), F(1), F(0)
    if q <= 4:
        return F(0), F(2 * (q - 1), 3 * q - 4), F(q - 2, 3 * q - 4)
    if committed:
        return F(0), F(q - 2, q - 1), F(1, q - 1)
    denominator = 5 * q * q - 19 * q + 16
    return (
        F(q * q - 6 * q + 6, denominator),
        F((3 * q - 4) * (q - 2), denominator),
        F((q - 1) * (q - 2), denominator),
    )


def dual(q, committed):
    """Oblivious mixtures. Each line prices the ratio to the best of the three."""
    if q < 1:
        raise ValueError("empty batch")
    if q <= 2:
        return {"one" if q == 1 else "fan": F(1)}
    if q <= 4:
        return dict(fan=F(2 * (q - 1), 3 * q - 4), chain=F(q - 2, 3 * q - 4))
    if committed:
        return dict(fan=F(1, q - 1), split=F(q - 2, q - 1))
    split = F(2 * (q - 2), q - 3)
    weights = dict(fan=(split + 2 * (q - 1)) / (q - 2), split=split, earliest=F(1))
    return {k: v / sum(weights.values()) for k, v in weights.items()}


def value(q, committed):
    if q <= 2:
        return F(1)
    if q <= 4:
        return F(q * q - 2, 3 * q - 4)
    if committed:
        return F((q - 1) ** 2 + 1, 2 * (q - 1))
    return F(2 * q**3 - 7 * q * q + 4 * q + 2, 5 * q * q - 19 * q + 16)


def certify(q, committed):
    p = probabilities(q, committed)
    d = dual(q, committed)
    v = value(q, committed)
    if max(payoff(q, *p).values()) != v or sum(d.values()) != 1 or min(d.values()) < 0:
        raise ValueError("invalid schedule bound")
    for j in range(int(committed), 3):
        chosen = payoff(q, *(F(i == j) for i in range(3)))
        if sum(prob * chosen[tag] for tag, prob in d.items()) < v:
            raise ValueError("invalid lower witness")
    return dict(p=list(map(str, p)), dual={k: str(w) for k, w in d.items()}, ratio=str(v))
