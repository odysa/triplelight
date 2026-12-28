"""Prospective arithmetic only. Never launches a worker, builds code or measures time."""

from copy import deepcopy
from gzip import decompress
from itertools import product
from math import prod
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from freeze import (
    ARMS,
    HISTORIES,
    PROBES,
    assignments,
    check_schedule,
    encode,
    planned_calls,
    schedule,
)
from panel import MODES, P, PASSES, R, X, sha

HERE = Path(__file__).resolve().parent

CLOCKS = ("native_ns", "wall_ns", "cpu_us")
COUNTERS = set(
    "power_states power_steps power_centers power_witnesses closure_keys spoke_steps".split()
)
FIELDS = ("phase", "slot", "mode", "arm", "block")


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def number(value, minimum=0):
    check(type(value) is int and value >= minimum, "invalid clock or counter")
    return value


def check_trace(trace, q, profiles):
    check(all(trace[k] == q[k] for k in ("arm", "case", "mode", "slot")), "diagnostic position")
    expected = ["power"] if q["case"] == P and q["arm"] in ("power", "all") else []
    check(
        trace["valid"] is True
        and trace["declines"] == []
        and trace["expected"] == trace["admitted"] == expected,
        "diagnostic decision",
    )
    number(trace["plans"], 1)
    check(len(trace["events"]) == len(expected), "event count")
    if not expected:
        return 0
    event = trace["events"][0]
    check(
        event["op"] == "power" and event["outcome"] == "admit" and event["input"] == 1,
        "power disposition",
    )
    counters = event["counters"]
    check(set(counters) == COUNTERS, "power counters")
    for k, v in counters.items():
        check(number(v, 1) < 2 ** (128 if k == "power_witnesses" else 64), "counter width")
    check(
        number(event["output"], 1) <= 2**18
        and counters["power_states"] <= 31
        and counters["closure_keys"] <= 2**18,
        "power budget",
    )
    check(
        counters["power_centers"] <= min(counters["power_witnesses"], counters["power_steps"])
        and counters["power_steps"] + counters["spoke_steps"] <= 2**21,
        "power work",
    )
    check(event == profiles.setdefault("power", event), "inconsistent power profiles")
    return 1


def validate(program, ledgers):
    """Withhold the entire diagnostic on any incomplete or unverified planned slot."""
    check_schedule(program)
    lookup = {}
    for phase, n_calls in (("diagnostic", 24), ("timing", 360)):
        d = ledgers[phase]
        design = [v for v in program if v["phase"] == phase]
        check(
            d["accepted"] is True
            and d["status"] == "complete"
            and d["stage"] == "closed"
            and d["reason"] is None,
            "unaccepted phase",
        )
        check(
            len(d["sessions"]) == len(design)
            and len(d["calls"]) == n_calls
            and len(d["activation"]) == (24 if phase == "diagnostic" else 0),
            "phase counts",
        )
        cursor = hits = 0
        profiles = {}
        for plan, s in zip(design, d["sessions"], strict=True):
            check(all(encode(plan[k]) == encode(s[k]) for k in FIELDS), "session position")
            check(
                s["healthy"] is True
                and s["status"] == "complete"
                and s["workers"] == 1
                and s["resident_before"] == 0,
                "worker health or eviction",
            )
            check(number(s["resident_after"]) <= 6457914, "resident page count")
            check(len(list(assignments(plan))) == s["assigned"], "session size")
            peak = number(s["peak_bytes"], 1)
            wall = high = 0
            for cache, ordinal, case in assignments(plan):
                q = d["calls"][cursor]
                check(all(encode(q[k]) == encode(plan[k]) for k in FIELDS), "call position")
                check(
                    (q["cache"], q["ordinal"], q["case"]) == (cache, ordinal, case),
                    "call order",
                )
                check(
                    q["worker"] == 1
                    and q["status"] == "ok"
                    and all(
                        q[k] is True
                        for k in ("session_healthy", "verified", "attempted", "present")
                    ),
                    "call disposition",
                )
                check(
                    q["historical"] == "agree" and q["reference"] == "match", "incorrect answer"
                )
                number(q["cpu_us"])
                high = number(q["peak_bytes"], max(1, high))
                check(high <= peak, "session peak")
                if phase == "diagnostic":
                    check(q["native_ns"] is None and q["wall_ns"] is None, "timed diagnostic")
                    hits += check_trace(d["activation"][cursor], q, profiles)
                else:
                    wall += number(q["wall_ns"], number(q["native_ns"], 1))
                    key = q["mode"], q["block"], plan["cases"][0], q["arm"], cache, case
                    check(key not in lookup, "duplicate call")
                    lookup[key] = q
                cursor += 1
            check(
                number(s["startup_ns"]) + wall
                <= number(s["elapsed_ns"], 1)
                <= number(s["outer_ns"], 1),
                "session bracket",
            )
        check(
            cursor == n_calls and hits == (4 if phase == "diagnostic" else 0),
            "diagnostic admissions or call count",
        )
    check(len(lookup) == 360, "missing timing assignments")
    return lookup


def ratio(rows, num, den):
    if not rows:
        return None
    x, y = prod(num(r) for r in rows), prod(den(r) for r in rows)
    return (x / y) ** (1 / len(rows)) if x and y else None


def arm_summary(pairs):
    """Each pair contains baseline and candidate calls for the same primer in one block."""

    def geo(group, c="native_ns"):
        return ratio(group, lambda t: t[0][c], lambda t: t[1][c])

    earlier = [t for t in pairs if t[0]["slot"] < t[1]["slot"]]
    later = [t for t in pairs if t[0]["slot"] > t[1]["slot"]]
    check(len(pairs) == 6 and len(earlier) == len(later) == 3, "pair balance")
    drops = [geo(pairs[:i] + pairs[i + 1 :]) for i in range(6)]
    return dict(
        n=6,
        ratios={k: geo(pairs, k) for k in CLOCKS},
        baseline_first=geo(earlier),
        candidate_first=geo(later),
        losses=sum(a["native_ns"] < b["native_ns"] for a, b in pairs),
        ties=sum(a["native_ns"] == b["native_ns"] for a, b in pairs),
        wins=sum(a["native_ns"] > b["native_ns"] for a, b in pairs),
        slower_gt_1_5=sum(3 * a["native_ns"] < 2 * b["native_ns"] for a, b in pairs),
        mean_delta_ns=sum(b["native_ns"] - a["native_ns"] for a, b in pairs) / 6,
        omit_range=[min(drops), max(drops)],
    )


def comparison(index, mode, cache, case, trial):
    groups = {h: [] for h in HISTORIES}
    records = []
    for b in range(6):
        r = dict(block=b)
        for h, tag in ((P, "P"), (R, "R")):
            pair = tuple(index[mode, b, h, a, cache, case] for a in ("unset", trial))
            groups[h].append(pair)
            for q in pair:
                label = tag + "_" + q["arm"]
                r[label + "_slot"] = q["slot"]
                r[label + "_ns"] = q["native_ns"]
            r[tag + "_delta_ns"] = pair[1]["native_ns"] - pair[0]["native_ns"]
        # Interaction >1 means a larger relative candidate cost after P.
        r["num"] = r["P_" + trial + "_ns"] * r["R_unset_ns"]
        r["den"] = r["P_unset_ns"] * r["R_" + trial + "_ns"]
        r["delta_change_ns"] = r["P_delta_ns"] - r["R_delta_ns"]
        records.append(r)

    def estimate(rows):
        return ratio(rows, lambda v: v["num"], lambda v: v["den"])

    drops = [estimate(records[:i] + records[i + 1 :]) for i in range(6)]
    return dict(
        mode=mode,
        cache=cache,
        case=case,
        baseline="unset",
        candidate=trial,
        blocks=records,
        primary=cache == "cold" and case == X and trial == "all",
        within_primer={k: arm_summary(v) for k, v in groups.items()},
        interaction=estimate(records),
        omit_range=[min(drops), max(drops)],
        above_one=sum(r["num"] > r["den"] for r in records),
        below_one=sum(r["num"] < r["den"] for r in records),
        ties=sum(r["num"] == r["den"] for r in records),
        mean_delta_change_ns=sum(r["delta_change_ns"] for r in records) / 6,
    )


def score(program, data):
    index = validate(program, data)
    results = [
        comparison(index, *keys) for keys in product(MODES, PASSES, PROBES, ("all", "power"))
    ]
    check(sum(r["primary"] for r in results) == 2, "primary denominator")
    primers = []
    for mode, h, a in product(MODES, HISTORIES, ARMS):
        calls = [index[mode, b, h, a, "cold", h] for b in range(6)]
        primers.append(
            dict(
                mode=mode, primer=h, arm=a, n=6, **{k: sum(q[k] for q in calls) for k in CLOCKS}
            )
        )
    return dict(
        accepted=True,
        diagnostic_calls=24,
        admissions=4,
        timing_calls=360,
        comparisons=results,
        primer_totals=primers,
    )


def fixture(program):
    """Small synthetic integers for arithmetic tests only. No fixture is written to disk."""
    data = {
        phase: dict(
            accepted=True,
            status="complete",
            stage="closed",
            reason=None,
            sessions=[],
            calls=[],
            activation=[],
        )
        for phase in ("diagnostic", "timing")
    }
    for s in program:
        rec = data[s["phase"]]
        shared = {k: s[k] for k in FIELDS}
        rec["sessions"].append(
            dict(
                shared,
                assigned=len(list(assignments(s))),
                healthy=True,
                status="complete",
                workers=1,
                resident_before=0,
                resident_after=1,
                peak_bytes=10,
                startup_ns=10,
                elapsed_ns=2000,
                outer_ns=2010,
            )
        )
        for cache, ordinal, q in assignments(s):
            diagnostic = cache == "diagnostic"
            duration = 100
            if cache == "cold" and q == X and s["cases"][0] == P:
                duration = dict(unset=100, all=200, power=150)[s["arm"]]
            rec["calls"].append(
                dict(
                    shared,
                    cache=cache,
                    case=q,
                    ordinal=ordinal,
                    worker=1,
                    status="ok",
                    session_healthy=True,
                    verified=True,
                    attempted=True,
                    present=True,
                    historical="agree",
                    reference="match",
                    peak_bytes=10,
                    cpu_us=1,
                    native_ns=None if diagnostic else duration,
                    wall_ns=None if diagnostic else duration + 1,
                )
            )
            if diagnostic:
                op = ["power"] if q == P and s["arm"] != "unset" else []
                events = (
                    [
                        dict(
                            op="power",
                            outcome="admit",
                            input=1,
                            output=1,
                            counters={k: 1 for k in COUNTERS},
                        )
                    ]
                    if op
                    else []
                )
                rec["activation"].append(
                    dict(
                        slot=s["slot"],
                        arm=s["arm"],
                        mode=s["mode"],
                        case=q,
                        plans=1,
                        expected=op,
                        admitted=op,
                        valid=True,
                        events=events,
                        declines=[],
                    )
                )
    return data


def self_test(program):
    data = fixture(program)
    r = score(program, data)["comparisons"]
    for v in r:
        if v["primary"]:
            check(
                v["interaction"] == 2
                and v["mean_delta_change_ns"] == 100
                and v["above_one"] == 6,
                "primary arithmetic",
            )
            check(v["within_primer"][P]["ratios"]["native_ns"] == 0.5, "direction")
        elif v["case"] == X and v["cache"] == "cold":
            check(
                v["interaction"] == 1.5 and v["within_primer"][P]["slower_gt_1_5"] == 0,
                "strict threshold",
            )
        else:
            check(v["interaction"] == 1 and v["ties"] == 6, "negative controls")
    changes = [
        ("timing", "calls", 0, "case", "unknown"),
        ("timing", "calls", 1, "ordinal", 1),
        ("timing", "calls", 2, "native_ns", 0),
        ("timing", "calls", 3, "cache", "cold"),
        ("timing", "calls", 4, "reference", "mismatch"),
        ("timing", "calls", 7, "verified", False),
        ("timing", "sessions", 0, "resident_before", 1),
        ("timing", "sessions", 1, "workers", 2),
        ("timing", "sessions", 2, "elapsed_ns", 1),
        ("timing", "sessions", 4, "healthy", False),
        ("diagnostic", "activation", 4, "events", []),
        ("diagnostic", "activation", 1, "valid", False),
    ]
    for phase, group, i, k, value in changes:
        altered = deepcopy(data)
        altered[phase][group][i][k] = value
        try:
            score(program, altered)
        except ValueError:
            continue
        raise AssertionError("accepted tampered input")
    print(
        "Synthetic arithmetic, direction, equality, 1.5 threshold and 12 rejection tests passed. No trial run."
    )


def main(args):
    if not __debug__:
        raise RuntimeError("Assertions required")
    if args == ["--self-test"]:
        self_test(schedule())
        return
    if len(args) != 3:
        raise SystemExit(
            "score.py --self-test | FROZEN_DIRECTORY REGISTRATION_SHA256 PROJECTED_PHASE_DIRECTORY"
        )
    fixed, pin, source = Path(args[0]), args[1], Path(args[2])
    raw = (fixed / "registration.json").read_bytes()
    check(sha(raw) == pin, "registration pin")
    reg = json.loads(raw)
    for name, h in reg["source_hashes"].items():
        check(sha((HERE / name).read_bytes()) == h, "source pin")
    check(
        (fixed / "schedule.json").read_bytes() == encode(schedule())
        and sha(encode(schedule())) == reg["schedule_sha256"],
        "schedule pin",
    )
    check(
        (fixed / "assignments.tsv").read_bytes() == planned_calls(schedule())
        and sha(planned_calls(schedule())) == reg["assignments_sha256"],
        "assignment pin",
    )
    ledgers = {}
    for phase in ("diagnostic", "timing"):
        raw = decompress((source / (phase + ".json.gz")).read_bytes())
        ledgers[phase] = json.loads(raw)
        check(encode(ledgers[phase]) == raw, "noncanonical ledger")
    print(encode(score(schedule(), ledgers)).decode("ascii"), end="")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, KeyError, TypeError, AssertionError, EOFError) as exc:
        print(
            "Withheld. Review the full original assignment and failure ledgers.",
            str(exc),
            file=sys.stderr,
        )
        raise SystemExit(1)
