"""Small checks that exercise rejection independently of the transport digest."""

from itertools import chain

import analysis
import readings
from readings import check


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("corrupt input accepted")


def test(cases, diagnostics, sessions, study, same):
    raw = list(readings.read("sessions.tsv", {"api", "arm"}, {"user_s", "system_s"}))
    reject(readings.observed_sessions, [raw[1], raw[0], *raw[2:]])
    for field in ({"exit": 1}, {"assigned": 473}, {"peak_bytes": 0}, {"user_s": float("nan")}):
        reject(readings.observed_sessions, [raw[0] | field, *raw[1:]])

    source = readings.read("calls.tsv.gz", {"query", "status"})
    first, second = next(source), next(source)
    source.close()
    for field in ({"ordinal": 1}, {"status": "bad"}, {"rows": first["rows"] + 1},
                  {"query_ns": 0}, {"drop_ns": -1}, {"query": second["query"]}):
        # Keep the suffix intact so a missing second call cannot mask a bad check.
        calls = readings.read("calls.tsv.gz", {"query", "status"})
        next(calls)
        reject(readings.calls, cases, sessions, chain([first | field], calls))
        calls.close()
    reject(readings.calls, cases, sessions, iter([first]))
    calls = readings.read("calls.tsv.gz", {"query", "status"})
    reject(readings.calls, cases, sessions, chain([first], calls))
    calls.close()

    def invalid_drop():
        for r in readings.read("calls.tsv.gz", {"query", "status"}):
            if sessions[r["session"]]["api"] == "http":
                r["drop_ns"] = 1
            yield r

    source = invalid_drop()
    reject(readings.calls, cases, sessions, source)
    source.close()

    rows = list(diagnostics.values())
    reject(readings.diagnostics, cases, rows[1:])
    reject(readings.diagnostics, cases, rows + [rows[0]])
    for field in ({"pairs": -1}, {"seeks": 0}, {"rounds": 0}):
        reject(readings.diagnostics, cases, [rows[0] | field, *rows[1:]])
    reject(same, study, study | {"primary": study["primary"] | {"i/SN": True}})
    reject(same, study, study | {"n": 30336.0})

    check(analysis.metrics(range(1, 38)) == [703, 19, 36, 37], "nearest rank")
    check(analysis.limits([.99, 2, 1.05, 1.05], 1.5), "inclusive thresholds")
    for values, worst in (([1, 1, 1, 1], 1), ([.9, 1, 1.051, 1], 1),
                          ([.9, 1, 1, 1.051], 1), ([.9, 1, 1, 1], 1.501)):
        check(not analysis.limits(values, worst), "failure threshold")
    # A small total can conceal a repeatable regression on a cheap question.
    hidden = analysis.compare(["rare", "large"], [[2, 50]] * 8, [[1, 100]] * 8)
    check(hidden["speed"][0] < 1 and hidden["loss"] == 1 and hidden["slow"] == 8
          and hidden["worst"] == "rare" and not hidden["passed"], "masked regression")
