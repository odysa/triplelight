"""Positive bridges with negative stretches, delayed credits and a prepaid anchor."""

FAMILIES = ("credit", "shift", "late", "negative", "anchor")
SCALES = (("", 127), ("cap-", 1200), ("billion-", 32768))
EXTRA = {
    prefix + family: (family, n + int(family == "anchor"), n)
    for family in FAMILIES
    for prefix, n in SCALES
}


def expected(kind, left, right):
    """The full private bridge connects every surviving row to every live column."""
    n = len(right)
    if kind == "credit":
        return sum(left[:-1]) * sum(right[1:]) + left[-1] * right[0]
    if kind == "anchor":
        return sum(left[:-1]) * sum(right) + left[-1] * right[0]
    if kind == "shift":
        return sum(left[: n // 4]) * sum(right)
    if kind == "late":
        return sum(left[-12:]) * sum(right)
    if kind == "negative":
        return 0
    raise ValueError(kind)


def optimum(kind, n):
    if n < 48:
        raise ValueError("the bridge price assumes at least 12 positive rows unless disconnected")
    if kind == "negative":
        return 3 * n
    return 6 * n + {"late": 0, "shift": 0, "credit": 4, "anchor": 5}[kind]


def before(kind, n):
    if kind == "anchor":
        # Introduce h before all dummy predecessors and the unmatched
        # source under either sorted or first-appearance term assignment.
        yield "h", "y00000"
        for i in range(n // 2):
            yield f"q{i:05}", "y00000"


def edges(kind, n):
    for i in range(n):
        s, t = f"s{i:05}", f"t{i:05}"
        x, y = f"x{i:05}", f"y{i:05}"
        if kind == "credit" and i + 1 == n:
            yield s, "leaf"
        else:
            yield s, x
            if (
                kind in ("anchor", "credit")
                or kind == "shift"
                and i < n // 4
                or kind == "late"
                and i + 12 >= n
            ):
                yield x, "h"
        if kind == "credit" and i == 0:
            yield "leaf", t
        else:
            if kind != "anchor" or i != 0:
                yield "h", y
            yield y, t
    if kind == "anchor":
        yield f"s{n:05}", "y00000"
