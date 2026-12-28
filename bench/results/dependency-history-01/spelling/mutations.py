"""Reject corrupted calls and exercise the estimator on small adversarial examples."""

from itertools import chain
from math import isclose

import criteria as c
import observations as obs
from observations import BLOCKS, check


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("unexpected acceptance")


def observations(cases, sessions):
    raw = list(obs.read("sessions.tsv", {"api", "arm"}, {"user_s", "system_s"}))
    reject(obs.observed_sessions, [raw[1], raw[0], *raw[2:]])
    for change in ({"exit": 1}, {"assigned": 947}, {"peak_bytes": 0}, {"user_s": float("nan")}):
        reject(obs.observed_sessions, [raw[0] | change, *raw[1:]])
    order = obs.orders(cases)
    rows = list(obs.read("diagnostics.tsv", {"arm", "query"}))
    reject(obs.diagnostics, cases, order[0], rows[1:])
    reject(obs.diagnostics, cases, order[0], rows + [rows[0]])
    for change in ({"rows": 0}, {"events": -1}, {"peak_bytes": rows[0]["peak_bytes"] + 1}):
        reject(obs.diagnostics, cases, order[0], [rows[0] | change, *rows[1:]])

    def corrupt(call=None, outcome=None, duplicate=False):
        samples = obs.read("calls.tsv.gz", {"api", "arm", "case"})
        statuses = obs.read("checks.tsv.gz", {"status"})
        x, y = next(samples), next(statuses)
        start = [x, x] if duplicate else [x | (call or {})]
        reject(obs.calls, cases, order, sessions, chain(start, samples),
               chain([y | (outcome or {})], statuses))
        samples.close()
        statuses.close()

    for change in ({"case": order[0][1]}, {"pass": 1}, {"arm": "F"}, {"ns": 0}):
        corrupt(call=change)
    for change in ({"ordinal": 1}, {"status": "bad"}, {"rows": -1}, {"drop_ns": -1}):
        corrupt(outcome=change)
    corrupt(duplicate=True)
    reject(obs.calls, cases, order, sessions, iter([]), None)


def held_blocks():
    # Opposite winners cancel in the total. Both cost three times as much either way
    # when the losing spelling is used for each panel.
    direct, inverse = [[10] * 8, [30] * 8], [[30] * 8, [10] * 8]
    forecast = c.forecast(direct, inverse)
    check(forecast == [[0, 1]] * 8, "panel-specific choices")
    check(c.margin(direct, inverse)["r"] == 1, "offsetting winners")
    slow = c.select(direct, inverse, forecast, True)
    fast = c.select(direct, inverse, forecast)
    check(isclose(c.margin(slow, fast)["r"], 3), "held penalty")
    for fold in c.FOLDS:
        altered = [[700 if b in fold else x[b] for b in BLOCKS] for x in direct]
        predicted = c.forecast(altered, inverse)
        check(all(predicted[b] == forecast[b] for b in fold), "held block leakage")

    # Three training wins in each direction. Ties choose direct.
    x, y = [[10, 100] * 4], [[100, 10] * 4]
    check(c.forecast(x, y) == [[0]] * 8, "tie rule")
    # Per-fold sums match even though only one spelling can meet a 50 us deadline.
    x, y = [[v * 1000 for v in row] for row in (x[0], y[0])]
    split = c.robustness(["review-01-add"], [x], [y], [x])
    check(split["full"]["pooled"] == 1 and split["deadline_us"]["50"] == [0, 4, 4, 0],
          "absolute budgets")
    # Two panels from change 1 and one from change 2 carry unequal history weights.
    names = ["review-01-add", "review-01-drop", "review-02-add"]
    result = c.summarize(names, [[[11, 10], [10, 10], [12, 10]]])
    check(result["within"]["110"] == 2 and result["history_110"] == 0.5,
          "transition weights")
    check(c.metrics(range(1, 38)) == [703, 19, 36, 37], "nearest rank")
    for ratio in (1 / 1.05, 1.05):
        check(c.gate(ratio, 1, 1.5, .99), "inclusive range")
    for args in ((1.051, 1, 2, .99), (.95, 1, 2, .99), (1, 1, 1, .99), (1, 1, 2, 1)):
        check(not c.gate(*args), "strict inequalities")


def test(cases, sessions, study, same):
    observations(cases, sessions)
    held_blocks()
    reject(same, study, study | {"gate": not study["gate"]})
    reject(same, study, study | {"n": float(study["n"])})
