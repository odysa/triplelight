"""Verify the published receipt, fixed balanced schedules and diagnostic gates."""

import gzip
from hashlib import sha256
from itertools import pairwise, product
import json
from math import isclose
from pathlib import Path

from earlier import check as earlier
from estimates import ARMS, CASES, MODES, OPS, PASSES

ROOT = Path(__file__).resolve().parent
DESIGN_PIN = "59e1c4ab36aa44514ee7436cfc0079b895feca9f0b1736700d672706789ebe61"
COMMON = "phase block slot arm mode"
SESSION = COMMON + " assigned status workers elapsed_ns outer_ns startup_ns resident_before resident_after peak_bytes healthy"
CALL = COMMON + " cache case ordinal status worker cpu_us native_ns wall_ns peak_bytes reference historical attempted present verified session_healthy"
TRACE = "slot mode arm case plans events expected admitted declines valid"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(name):
    raw = (ROOT / name).read_bytes()
    if name.endswith(".gz"):
        raw = gzip.decompress(raw)
    if ".jsonl" in name:
        return [json.loads(row) for row in raw.splitlines()]
    return json.loads(raw)


def same(actual, stored, key):
    """Compare structure and scalar types exactly. Permit libm rounding only."""
    require(type(actual) is type(stored), key)
    if isinstance(actual, list):
        require(len(actual) == len(stored), key)
        for a, b in zip(actual, stored, strict=True):
            same(a, b, key)
    elif isinstance(actual, dict):
        require(actual.keys() == stored.keys(), key)
        for field in actual:
            same(actual[field], stored[field], field)
    elif isinstance(actual, float):
        require(isclose(actual, stored, rel_tol=1e-12, abs_tol=1e-14), key)
    else:
        require(actual == stored, key)


def square(domain, labels):
    def shuffle(kind, values):
        def key(v):
            code = f"wd-path-reduce-152-r1/{domain}-{kind}/{v}".encode("ascii")
            return sha256(code).digest()
        return sorted(values, key=key)

    columns = shuffle("labels", labels)
    rows = [[columns[(x + d) % 6] for x in (0, 1, 5, 2, 4, 3)]
            for d in shuffle("rows", range(6))]
    require(all(set(column) == set(labels) for column in zip(*rows)), "column balance")
    require(len({e for row in rows for e in pairwise(row)}) == 30, "neighbor balance")
    return rows


def schedule():
    rows = [dict(phase="diagnostic", slot=slot, mode=m, arm=a, cases=list(CASES), block=-1)
            for slot, (m, a) in enumerate(product(MODES, ARMS), 1)]
    arms, cases = square("arms", ARMS), square("queries", CASES)
    slot = 0
    for block in range(6):
        for mode in MODES[::-1] if block % 2 else MODES:
            step = 1 if mode == "ids" else -1
            for arm in arms[block][::step]:
                slot += 1
                rows.append(dict(phase="timing", slot=slot, mode=mode, arm=arm,
                                 cases=cases[block][::step], block=block))
    return rows


def provenance():
    require(sha256((ROOT / "experiment.json").read_bytes()).hexdigest() == DESIGN_PIN, "design")
    pin = read("experiment.json")["schedule_sha256"]
    require(sha256((ROOT / "schedule.json").read_bytes()).hexdigest() == pin, "schedule digest")
    same(schedule(), read("schedule.json"), "schedule")
    previous = (ROOT / "earlier/receipt.json").read_bytes()
    require(sha256(previous).hexdigest() == earlier.RECEIPT, "earlier receipt")
    earlier.review(json.loads(previous, object_pairs_hook=earlier.unique))


def positive(x):
    return type(x) is int and x > 0


def admission(q, record, profiles):
    require(set(record) == set(TRACE.split()), "diagnostic fields")
    for field in ("slot", "mode", "arm", "case"):
        same(record[field], q[field], "diagnostic order")
    op = OPS.get(q["case"])
    expected = [op] if op and q["arm"] in (op, "all") else []
    require(record["valid"] is True and positive(record["plans"]), "plan")
    require(record["admitted"] == record["expected"] == expected and record["declines"] == [],
            "diagnostic disposition")
    require(isinstance(record["events"], list) and len(record["events"]) == len(expected),
            "diagnostic event count")
    for event in record["events"]:
        require(set(event) == {"op", "outcome", "counters", "input", "output"}, "counter fields")
        require(event["op"] == op and event["outcome"] == "admit", "diagnostic operator")
        require(positive(event["input"]) and positive(event["output"]), "operator cardinalities")
        work = event["counters"]
        require(set(work) == earlier.COUNTERS[op] and all(positive(v) for v in work.values()),
                "diagnostic work")
        same(event, profiles.setdefault(op, event), "operator consistency")
    return len(expected)


def check_records(phase, sessions, calls, traces):
    design = [d for d in schedule() if d["phase"] == phase]
    diagnostic = phase == "diagnostic"
    passes = PASSES[phase]
    require(len(sessions) == len(design) and len(calls) == 6 * len(design) * len(passes),
            "incomplete assignment")
    require(len(traces) == (len(calls) if diagnostic else 0), "diagnostic separation")
    cursor = admitted = 0
    profiles = {}
    for s, d in zip(sessions, design, strict=True):
        require(set(s) == set(SESSION.split()), "session fields")
        key = {k: d[k] for k in COMMON.split()}
        same({k: s[k] for k in key}, key, "session identity")
        same([s["status"], s["healthy"], s["workers"], s["resident_before"], s["assigned"]],
             ["complete", True, 1, 0, 6 * len(passes)], "session checks")
        require(all(positive(s[x]) for x in ("peak_bytes", "startup_ns", "outer_ns", "elapsed_ns",
                                              "resident_after")), "session counts")
        require(s["outer_ns"] >= s["elapsed_ns"] >= s["startup_ns"], "session bounds")
        duration = s["startup_ns"]
        for cache in passes:
            for ordinal, case in enumerate(d["cases"], 1):
                q = calls[cursor]
                require(set(q) == set(CALL.split()), "request fields")
                expected = dict(key, cache=cache, case=case, ordinal=ordinal, status="ok", worker=1,
                                reference="match", historical="agree", session_healthy=True,
                                attempted=True, present=True, verified=True)
                same({k: q[k] for k in expected}, expected, "request identity or match")
                require(positive(q["peak_bytes"]) and q["peak_bytes"] <= s["peak_bytes"]
                        and positive(q["cpu_us"]), "worker counters")
                if diagnostic:
                    require(q["native_ns"] is None and q["wall_ns"] is None, "diagnostic latency")
                    admitted += admission(q, traces[cursor], profiles)
                else:
                    require(positive(q["native_ns"]) and positive(q["wall_ns"])
                            and q["native_ns"] <= q["wall_ns"], "request duration")
                    duration += q["wall_ns"]
                cursor += 1
        require(s["elapsed_ns"] >= duration, "session duration")
    require(admitted == (12 if diagnostic else 0), "admission denominator")
