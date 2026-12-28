"""In-memory positive and negative controls. No worker or timer."""

from copy import deepcopy
from csv import DictReader
from gzip import compress
from io import StringIO
import zlib

import report
from score import check


def rejected(fn, *args):
    try:
        fn(*args)
    except (ValueError, TypeError, KeyError, IndexError, zlib.error):
        return
    raise AssertionError("accepted invalid evidence")


def thresholds():
    def constant(u, a, v, b):
        return [dict(block=i, P_unset_ns=u, P_all_ns=a, R_unset_ns=v, R_all_ns=b)
                for i in range(6)]

    m = 1_000_000
    full = report.summaries(constant(4*m, 5*m, m, m))[0]
    check(full["P_mean_loss_at_least_1ms"] and not full["interaction_above_1_25"]
          and not full["history_screen"], "strict interaction and inclusive loss")
    k = 10**16
    full = report.summaries(constant(4*k, 5*k + 1, m, m))[0]
    check(full["history_screen"], "exact product despite display rounding")
    rows = constant(m, m, m, m)
    rows[0]["P_all_ns"] = 10*m
    full, drop, *_ = report.summaries(rows)
    check(full["interaction_above_1_25"] and full["P_mean_loss_at_least_1ms"]
          and not full["history_screen"] and not drop["interaction_above_one"],
          "single influential block")
    rows = constant(m, 3*m, m, 2*m)
    full = report.summaries(rows)[0]
    check(full["both_primers_screen"] and full["history_screen"], "overlapping screens")
    rows[-1]["R_all_ns"] -= 1
    check(not report.summaries(rows)[0]["both_primers_screen"], "one nanosecond below threshold")


def arithmetic(tables):
    def rows(name):
        return list(DictReader(StringIO(tables[name].decode("ascii")), delimiter="\t"))

    counts = rows("coverage")
    check(sum(int(r["assigned"]) for r in counts) == 384, "coverage")
    check(all(r["admissions"] == "NA" for r in counts if r["phase"] == "timing"), "no trace")
    for r in rows("screens"):
        check(float(r["interaction"]) == 2 and float(r["mean_P_delta_ns"]) == 100
              and r["history_screen"] == ("0" if r["n"] == "6" else "NA"),
              "screen denominator and direction")
    pairs = rows("pairs")
    check(sum(int(r["loss"]) for r in pairs) == 24
          and sum(int(r["slower_gt_1_5"]) for r in pairs) == 12, "strict loss threshold")
    for r in rows("sessions"):
        extra = {"all": 100, "power": 50, "unset": 0}[r["arm"]] if r["primer"] == "P" else 0
        check(int(r["calls"]) == 30 and int(r["primer_native_ns"]) == 600
              and int(r["five_native_ns"]) == 6 * (500 + extra)
              and int(r["probes_native_ns"]) == 6 * (400 + extra)
              and int(r["outer_ns"]) == 6 * 2010, "primer once and four probes")
    for r in rows("posthoc"):
        if r["quantity"] == "outer_ns":
            check(int(r["ties"]) == 6 and float(r["U_over_candidate_total"]) == 1,
                  "outer interval is distinct")
        if r["quantity"] == "five_native_ns" and r["primer"] == "P" and r["candidate"] == "all":
            check(abs(float(r["U_over_candidate_geomean"]) - 5/6) < 1e-9, "five calls")


def run(program, fields, scorer, decode, inspect):
    thresholds()
    fixture = scorer.fixture(program)
    arithmetic(report.tables(fixture, inspect(fixture, program, fields, scorer)))
    header = bytes.fromhex("1f8b08000000000002ff")
    valid = header + compress(b"{}\n", mtime=0)[10:]
    check(decode(valid, scorer.encode) == {}, "canonical member")
    for blob in (valid[:-1], valid + valid, valid[:9] + b"\0" + valid[10:],
                 header + compress(b"{} ", mtime=0)[10:]):
        rejected(decode, blob, scorer.encode)

    def event(phase):
        return next(e for a in phase["activation"] for e in a["events"])

    bad_gate = (
        lambda d: d.update(accepted=False),
        lambda d: d["calls"][0].update(native_ns=1),
        lambda d: d["calls"][0].update(worker=True),
        lambda d: d["activation"].pop(),
        lambda d: d["activation"][0].update(admitted=["power"]),
        lambda d: event(d).update(input=True),
        lambda d: event(d).update(output=1 << 19),
        lambda d: event(d)["counters"].update(power_steps=1 << 21),
        lambda d: event(d).update(extra="unexpected"),
    )
    bad_timing = (
        lambda d: d.update(stage="recovery"),
        lambda d: d["sessions"][0].update(resident_before=1),
        lambda d: d["sessions"][0].update(workers=2),
        lambda d: d["sessions"][0].update(outer_ns=1),
        lambda d: d["sessions"][0].update(healthy=False),
        lambda d: d["sessions"][0].update(assigned=6),
        lambda d: d["activation"].append({}),
        lambda d: d["calls"].pop(),
        lambda d: d["calls"].reverse(),
        lambda d: d["calls"][1].update(reference="mismatch"),
        lambda d: d["calls"][3].update(cache="cold"),
        lambda d: d["calls"][2].update(status="timeout"),
        lambda d: d["calls"][1].update(native_ns=0),
        lambda d: d["calls"][0].update(ordinal=True),
        lambda d: d["calls"][-1].update(status="unissued", attempted=False),
        lambda d: d["calls"][0].update(extra="unexpected"),
    )
    for phase, changes in (("diagnostic", bad_gate), ("timing", bad_timing)):
        for change in changes:
            data = dict(fixture)
            data[phase] = deepcopy(fixture[phase])
            change(data[phase])
            rejected(inspect, data, program, fields, scorer)
