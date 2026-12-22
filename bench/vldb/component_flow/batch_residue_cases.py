"""Synthetic scan bills for hidden pulses and assumptions that may break."""

from fractions import Fraction

from .batch import Limits, Oracle, direct
from .batch_cap import Capacity, fan
from .batch_cases import identical, parity, witnesses
from .batch_residue import cuts, extra, price
from .validate import prove


def scans(profile, data):
    oracle = Oracle(profile, data)
    optimum, partition = oracle.optimum()

    def bill(order):
        result = oracle.cost(order)
        prove(result == direct(profile, data, order), "set-based walk disagrees")
        prove(result.total >= optimum, "cheaper than the offline optimum")
        return result

    def phases(clip):
        return tuple(bill(tuple(cuts(profile, i, clip=clip))) for i in range(profile.width))

    best = bill(partition)
    prove(best.total == optimum, "changed offline cost")
    return dict(
        best=best,
        greedy=bill(profile.greedy()),
        scalar=bill(tuple(range(1, profile.n + 1))),
        residue=phases(False),
        clipped=phases(True),
    )


def hidden(h, t, m, k, q, terminal, *, short=False):
    profile = fan(h, 3 * h - 1, t)
    if short:
        # Short readiness before t can block the very endpoint the
        # current phase needs. Truncating to readiness can waste it.
        profile = Capacity((t + 1,) * t + profile.ready[t:], h, profile.entry, profile.budget)
    data = identical(profile.n, range(t + h - m, t + h), k, q, terminal)
    result = scans(profile, data)
    expected = profile.n + m * (q - terminal)
    prove(result["best"] == (expected, k * q, False), "unexpected baseline")
    phases = result["residue"]
    prove(all(r.primary == expected for r in phases), "primary count changed")
    actual = Fraction(sum(r.fixed for r in phases), h)
    prove(actual == k * q * (1 + extra(h, m)), "failure to equalize the sparse jump")
    prove(expected + actual <= price(h, k, m) * result["best"].total, "finite-instance excess")
    return result


def pulse_panel():
    for h in range(2, 10):
        for m in range(1, h + 1):
            for t in range(2 * h):
                for k in (1, 3):
                    for q in (2, 8):
                        for terminal in (False, True):
                            key = h, t, m, k, q, terminal
                            yield "jump", key, hidden(*key)
    for h in range(3, 10):
        key = h, 1, h, 1, 8, False
        yield "short", key, hidden(*key, short=True)


def exceptions():
    for h in range(2, 10):
        n = h * 8
        profile = Limits((n,) * n, h)
        for k in (2, 3):
            for terminal in (False, True):
                for length in (h - 1, h):
                    colors = tuple((i // length) % 2 for i in range(n))
                    data = parity(colors, k, 16, terminal)
                    yield "shift", (h, k, terminal, length), scans(profile, data)

    # The early-success distinction uses the same hidden-internal-body
    # example as the earlier posting game. Use k=1 and only two owners.
    for q in (2, 8, 32, 128):
        for choice, data in enumerate(witnesses(1, q, 1)):
            yield "success", (q, choice), scans(Limits((2, 2), 2), data)
