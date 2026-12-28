"""Self-contained arithmetic replay and exhaustive oracle on small artificial batches."""

from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r
import runs


def distributions(n, k):
    for dividers in combinations(range(1, n + k), k - 1):
        positions = (0, *dividers, n + k)
        yield tuple(b - a - 1 for a, b in zip(positions, positions[1:]))


def oracle(s, d, k):
    if not s + d:
        return Fraction(0)

    # Every allocation of indistinguishable singles and doubles to labelled lanes.
    def value(x, y):
        return max(
            max((n + m) * (s + 2 * d), (n + 2 * m) * (s + d)) for n, m in zip(x, y, strict=True)
        )

    best = min(value(x, y) for x in distributions(s, k) for y in distributions(d, k))
    return Fraction(best, (s + d) * (s + 2 * d))


def check(s, d, k, truth, rng):
    expected, rows = runs.plan(s, d, k)
    seq = [1] * s + [2] * d
    rng.shuffle(seq)
    portion, assigned = runs.schedule(iter(seq), k)
    assert portion == expected == truth
    assert len(assigned) == len(rows) == min(s + d, k)
    assert sorted(i for block in assigned for i in block) == list(range(s + d))
    for group, row in zip(assigned, rows, strict=True):
        assert sorted(group) == group
        assert tuple(sum(seq[i] == size for i in group) for size in (1, 2)) == tuple(row)
        for setup, page in [(1, 0), (0, 1), (3, 7), (13, 2), (1, 1)]:
            total = setup * (s + d) + page * (s + 2 * d)
            assert sum(setup + page * seq[i] for i in group) <= portion * total


def negative(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted bad control")


def test_aggregates():
    data = r.read()
    r.verify(data)
    a, b = [r.derive(data, k) for k in ("rust", "http")]
    assert a["passed"] and b["passed"]
    assert abs(a["pooled"] - 4.495) < 1e-8 and abs(b["pooled"] - 3.900) < 1e-8
    assert a["additional_reads"] == 3.125 and b["additional_reads"] == 10.5
    assert a["serial_deficit"] > 0 and b["serial_deficit"] > 0
    assert a["curvature_floor"] == 4.485 and b["curvature_floor"] == 3.89
    assert b["cohorts"]["active"]["all_reads"] > b["cohorts"]["placebo"]["all_reads"]
    assert a["model_margin"] > 0.7 and 0 < b["model_margin"] < 0.3
    assert b["cohorts"]["active"]["whole"] > b["cohorts"]["placebo"]["whole"]
    assert b["cohorts"]["active"]["repeat"] > b["cohorts"]["placebo"]["repeat"]
    assert r.render(data) == (r.HERE / "RESULTS.md").read_text(encoding="utf8")
    for key in r.NAMES:
        for keys, value in [
            (("labels", "N", "n"), 2),
            (("labels", "O", "n"), True),
            (("cohorts", "placebo", "total_pages", "reads"), 0),
            (("cohorts", "active", "total_pages", "spo"), 46),
            (("cohorts", "active", "mean_10us", "delay"), 1001),
            (("cohorts", "active", "mean_ms", "elapsed"), 1),
            (("coverage", "test", "ok"), 79),
            (("observations", "both_orders_positive"), 1),
            (("labels", "N", "individual"), 1),
        ]:
            bad = deepcopy(data)
            cell = bad["interfaces"][key]
            for k in keys[:-1]:
                cell = cell[k]
            cell[keys[-1]] = value
            negative(r.verify, bad)
        fail = deepcopy(data)
        fail["interfaces"][key]["observations"]["omissions_positive"] = False
        assert not r.derive(fail, key)["passed"]
        narrow = deepcopy(data)
        arm = narrow["interfaces"][key]["labels"]
        arm["N"]["path"] = arm["B"]["path"] + round(r.RESCUE[key] / 10000)
        negative(r.derive, narrow, key)
    negative(r.unique, [("x", 1), ("x", 2)])
    for v, w, x, y in product(range(-2, 3), repeat=4):
        curve = (v - 2 * w + x, w - 2 * x + y)
        diff = v - w - x + y
        assert diff == sum(curve) and abs(diff) <= 2 * max(map(abs, curve))
        assert (v + 7) - (w + 12) - (x + 17) + (y + 22) == diff
    for depth in range(15):
        y = (depth, -depth, -depth, depth)
        assert sum(a * b for a, b in zip(y, (1, -1, -1, 1), strict=True)) == 4 * depth
        assert y[0] - 2 * y[1] + y[2] == y[1] - 2 * y[2] + y[3] == 2 * depth


def main():
    if not __debug__:
        raise ValueError("assertions disabled")
    test_aggregates()
    rng = random.Random(45)
    n = 0
    for s, d, k in product(range(7), range(7), range(1, 5)):
        check(s, d, k, oracle(s, d, k), rng)
        n += 1
    check(17, 14, 2, Fraction(16, 31), rng)
    check(1, 7, 3, Fraction(2, 5), rng)
    for args in [(-1, 1, 1), (1, -1, 1), (1, 1, 0), (1, 1, 1.0), (True, 2, 2)]:
        negative(runs.plan, *args)
    for seq in ([1, 2, 3], [True], [0], [2.0], ["2"]):
        negative(runs.schedule, seq, 2)
    print(f"aggregate checks passed, {n} small scheduling optima and two shape controls")


if __name__ == "__main__":
    main()
