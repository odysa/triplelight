"""Attack two schedules on the same lists, in both directions."""

from fractions import Fraction
from itertools import product

from .batch import Cost, Oracle, direct
from .batch_cap import fan
from .batch_cap_verify import run
from .batch_cases import identical
from .batch_edge import intersections, prices
from .batch_edge_cases import plan
from .batch_padding import policy
from .batch_padding_cases import pulsed
from .batch_scalar import TARGET
from .batch_sponsor_cases import witness
from .validate import prove


def paired(h, k, d, q, scalar, width):
    parts = (1, d, h - d - 2) if scalar else (d, h - d - 1)
    parts = tuple(i for i in parts if i)
    return witness(h, k, d, q, (0, h, 0, width), parts, d - parts[-1])


def shifted(h, k, d, q, scalar, terminal):
    base = fan(h, 3 * h, h - 1)
    online = base.augment(d)
    cuts = policy(base, d, 1) if scalar else online.greedy()
    start, end = h - 2, 2 * h - 2
    spans = intersections(cuts, start, end)
    groups = len(spans)
    singletons = sum(hi - lo == 1 for lo, hi in spans)
    data = pulsed(base.n, k, start, end, cuts, q, terminal)
    moves = (2 * groups - singletons) * q - (groups - singletons) - 1 - groups * terminal
    actual = Cost(base.n + moves, k * groups * q, False)
    aligned = Cost(base.n + q * groups, k * q, False)
    return base, data, cuts, plan(base.n, [(start, end)]), actual, aligned


def scans(h, k, d):
    ceiling = max(prices(h, k, d).values())
    target = TARGET if k == 2 else Fraction(13, 6)
    for q, scalar in product((2, 16), (False, True)):
        trials = [("coupled", False, paired(h, k, d, q, scalar, h - 2))]
        if h > 4:
            trials.insert(0, ("forced", False, paired(h, k, d, q, scalar, 2)))
        if k == 2:
            for terminal in (False, True):
                trials.append(("shift", terminal, shifted(h, k, d, q, scalar, terminal)))
        for arm, terminal, sample in trials:
            base, data, cuts, comparison, expected, aligned = sample
            online = base.augment(d)
            control = online.greedy()
            proposed = policy(base, d, 1)
            matches = cuts == (proposed if scalar else control)
            prove(matches == (arm != "forced"), "second-width mismatch")
            ref, observed = run(base, online, data, proposed)
            old = Oracle(online, data).cost(control)
            prove(old == direct(online, data, control), "saturation bill")
            assigned = observed if scalar else old
            if not matches:
                assigned = direct(online, data, cuts)
                prove(assigned == Oracle(online, data).cost(cuts), "forced control bill")
            prove(assigned == expected, "predicted charges")
            prove(aligned == direct(base, data, comparison) == Oracle(base, data).cost(comparison), "alignment")
            prove(ref.total <= aligned.total, "impossible comparison")
            prove(old.total <= ceiling * ref.total, "prior saturation guarantee")
            if k == 2:
                prove(observed.total <= target * ref.total, "single-lane guarantee")
            elif q == 16 and scalar:
                prove(observed.total > target * aligned.total, "expected adverse extension")
            key = h, k, d, q, terminal, "scalar" if scalar else "saturation"
            bills = (target, ref, aligned, old, observed)
            yield arm, key, bills if matches else (*bills, assigned)

    if k == 2:
        base = fan(h, h * 3, h - 1)
        online = base.augment(d)
        for q, terminal in product((2, 16), (False, True)):
            data = identical(base.n, (h, h + 1), k, q, terminal)
            ref, observed = run(base, online, data, policy(base, d, 1))
            old = direct(online, data, online.greedy())
            prove(old == Oracle(online, data).cost(online.greedy()), "identical bill")
            prove(observed.fixed == 2 * old.fixed == 2 * k * q, "extra fixed work")
            prove(observed.total <= target * ref.total, "scalar rule on identical keys")
            yield "separated", (h, k, d, q, terminal, "both"), (target, ref, None, old, observed)
