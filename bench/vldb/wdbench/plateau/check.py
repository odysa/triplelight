#!/usr/bin/env python3
"""Replay all rows, test invalid shortcuts, and refuse every smaller position count."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oracle import CellLimit, WIDTHS, controls, emit, matrix, primary, replay


def budget_checks():
    failures = schedules = 0
    for case, strategy, result in matrix():
        label, permission = strategy.split("-")
        m = permission == "meeting"
        original = tuple(case.pairs)
        cap = result["total"]["bid_cells"]
        for cells in range(cap):
            try:
                replay(case, label, m, cell_limit=cells)
            except CellLimit:
                failures += 1
            else:
                raise AssertionError((case.name, strategy, cells))
            assert original == case.pairs
        assert replay(case, label, m, cell_limit=cap) == result
        schedules += 1
    return dict(schedules=schedules, smaller_caps_refused=failures)


def check():
    table = StringIO()
    with redirect_stdout(table):
        emit()
    assert table.getvalue() == Path(__file__).with_name("counters.tsv").read_text()
    tests = {case.name: case for case in (*primary(), *controls())}
    assert len(tests) == 28
    untouched = {"paired/paired-third": 4, "meeting/meeting-third": 4, "paired/meeting-third": 8}
    for case in primary():
        for permission in ("paired", "meeting"):
            meet = permission == "meeting"
            key = permission + "/" + case.name.removesuffix("-inverse")
            small = replay(case, "plateau2", meet)
            assert small["total"]["bid_untouched"] == untouched.get(key, 0)
            assert small["total"]["bid_excess"] == untouched.get(key, 0)
            four = replay(case, "plateau4", meet)
            assert four == replay(case, "saturated", meet)
            assert not four["untouched"] and not four["total"]["bid_excess"]
    fan = {
        "plateau2": [65536, 27146, 0, 0, 0],
        "plateau4": [65536, 32768, 32768, 0, 0],
        "saturated": [65536, 29309, 29309, 22389, 0],
    }
    for suffix in ("", "-inverse"):
        for meet in (False, True):
            family = "meeting" if meet else "paired"
            case = tests[family + "-third" + suffix]
            side = int(case.inverse)
            clean = replay(case, "plateau2", meet)
            assert clean["parked"] == [(15, side, 4, 49634)]
            assert len(clean["untouched"]) == 4
            c = case.pairs[2]
            missing = replay(case, "plateau2", meet, omit=(4, 30, 40))
            assert Counter(missing["answers"]) + Counter({c: 2}) == Counter(case.truth())
            # Suppressing the reply on the third copy alone loses a new answer.
            if not meet:
                missed = replay(case, "plateau2", meet, omit=(40,))
                assert Counter(missed["answers"]) + Counter({case.pairs[5]: 1}) == Counter(case.truth())
            try:
                replay(case, "plateau2", meet, cell_limit=20)
            except CellLimit as refusal:
                assert (refusal.bid, refusal.decided) == (15, 4)
            else:
                raise AssertionError("expected late refusal")
            assert case.truth() == [case.pairs[i] for i in (1, 2, 4, 5, 6)]

            alt = tests["alias-five" + suffix]
            assert alt.truth() == [alt.pairs[i] for i in (0, 4, 5)]
            for label in WIDTHS:
                example = replay(alt, label, meet)
                payments = [e[-1] for e in example["events"] if e[3] == side and e[7:9] == (5, 0)]
                assert payments == fan[label]
                expected = {"plateau2": 6 if meet else 7, "plateau4": 1, "saturated": 0}
                assert example["total"]["bid_excess"] == expected[label] < len(example["untouched"])
            for label in WIDTHS:
                star = replay(tests["self-star" + suffix], label, meet)
                plus = replay(tests["self-plus" + suffix], label, meet)
                assert len(star["answers"]) == 4 and star["bids"] == []
                assert plus["answers"] == [(5, 5)] and len(plus["events"]) == 6
            pad = tests["padded-" + family + suffix]
            widths = [replay(pad, label, meet) for label in WIDTHS]
            assert [x["width"] for x in widths] == [2, 4, 5]
            assert len({x["total"]["bid_ticks"] for x in widths}) == 3
        parked = replay(tests["paid-late" + suffix], "plateau2", False)
        assert parked["parked"] == [(11, int(bool(suffix)), 4, 27146)]
        assert parked["total"]["bid_excess"] == 1 and not parked["untouched"]
        tie = replay(tests["tie-plus" + suffix], "plateau2", False)
        zero = replay(tests["tie-star" + suffix], "plateau2", False)
        assert tie["bids"][-1] == ((5, 5), 0, 3)
        assert tie["answers"] == zero["answers"] and tie["bids"][:-1] == zero["bids"]
        assert tie["total"]["free_rounds"] == 1 and len(tie["untouched"]) == 2
        assert {e[5] for e in tie["events"][-2:]} == {1, 5}
        assert {e[7:9] for e in tie["events"][-2:]} == {(5, 0)}
        assert tie["total"]["bid_excess"] == 2 and zero["total"]["bid_excess"] == 0
        assert len(tie["bids"]) == (13 if suffix else 12)
    return dict(budgets=budget_checks(), service_by_alias=fan, positive_controls=len(tests))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    print(json.dumps(check(), sort_keys=True, indent=2))
