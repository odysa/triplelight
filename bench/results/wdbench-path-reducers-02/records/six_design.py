"""Frozen six-arm study, public field vocabulary and consistency checks."""
from hashlib import sha256
from itertools import pairwise, product
import json

from six_metrics import ARMS, CASES, MODES, OPS, PASSES

COMMON = "phase block slot arm mode"
SESSION = COMMON + " assigned status workers elapsed_ns outer_ns startup_ns resident_before resident_after peak_bytes healthy"
CALL = COMMON + " cache case ordinal status worker cpu_us native_ns wall_ns peak_bytes reference historical attempted present verified session_healthy"
TRACE = "slot mode arm case plans events expected admitted declines valid"


EXCHANGE = set(("ok timeout memory_limit unsupported syntax storage_error error unexpected_result "
                "oversized_rows oversized_bytes invalid_answer unsupported_bnode").split())
ABORT = {"client_timeout", "transport_error", "worker_oom"}
MISSING = {"unissued", "torn_record", "unknown_after_stop", "rejected_record"}
NO_SESSION = {"partial", "unissued"}
STAGES = set("preflight reserve inspect evict service after verify postflight recovery".split())
REASONS = set("interrupted reserve io capacity source cache service evidence infrastructure recovered".split())
COUNTERS = {"chain": set(), "group": {"prefixes", "groups", "tests"},
            "power": set("power_states power_steps power_centers power_witnesses closure_keys spoke_steps".split())}
SCHEDULE = "7ffb7c6cbfd283f21c3938d2a5ec7e872efe7d82c9341b21c1431c7fea2011f8"
REVISIONS = {
    "main": dict(merged=765, commit="27887025e25b73765b39348a0ff35492f6e04553",
                 tree="8aed7fdb749c1b8cb7aa93ba49cac48878d96fb2"),
    "trial": dict(merged=766, commit="9591f562641cb6a94aff158ff98849a77e05f57b",
                  tree="cb26d7c8a379502d0ed6a0d6fe6185152dc6f93e"),
}
EXPERIMENT = dict(
    format="path-six-arm-v2", revisions=REVISIONS, same_boot=True, logical_cpus_visible=8,
    rayon_threads=4, schedule_sha256=SCHEDULE, store=dict(triples=1253567798, files=6, bytes=26451598094),
    references=dict(queries=2658, v3_cases=1249, missing=1409, panel=6, prior_sweeps=22,
                    direct_jena=4, supplementary=2, fresh_jena=False),
    worker_controls={"memory.max": 12 << 30, "memory.oom.group": 1, "memory.swap.max": 0},
    limits=dict(cache_mb=6144, cgroup_memory_mb=12288, memory_mb=1024, grace=2, startup_timeout=300,
                timeout=60, max_rows=100000, max_bytes=32 << 20),
    plans=dict(stats=False, disk=True, wide=False),
    flags={a: None if a in ("main", "unset") else a for a in ARMS},
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(x):
    return (json.dumps(x, separators=(",", ":"), sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def same(a, b, why):
    require(encode(a) == encode(b), why)


def exact(x, keys):
    require(type(x) is dict and x.keys() == set(keys.split()), "field set")


def number(x, low=0, high=(1 << 64)-1):
    require(type(x) is int and low <= x <= high, "numeric domain")
    return x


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


def admission(q, record, profiles):
    exact(record, TRACE)
    for field in ("slot", "mode", "arm", "case"):
        same(record[field], q[field], "diagnostic position")
    op = OPS.get(q["case"])
    expected = [op] if op and q["arm"] in (op, "all") else []
    require(record["valid"] is True and record["admitted"] == record["expected"] == expected
            and record["declines"] == [], "diagnostic disposition")
    number(record["plans"], 1)
    events = record["events"]
    require(type(events) is list and len(events) == len(expected), "diagnostic event count")
    for e in events:
        exact(e, "op outcome counters input output")
        require(e["op"] == op and e["outcome"] == "admit", "diagnostic operator")
        number(e["input"], 1, 1)
        n = number(e["output"], 1)
        w = e["counters"]
        require(type(w) is dict and w.keys() == COUNTERS[op], "diagnostic counter names")
        for key, val in w.items():
            number(val, 1, (1 << (128 if key == "power_witnesses" else 64))-1)
        if op == "group":
            g, p, t = w["groups"], w["prefixes"], w["tests"]
            require(g < p and p+t <= 1 << 23 and n <= min((p-g)*t, 1 << 16), "group budget")
        elif op == "power":
            require(w["power_states"] <= 31 and w["closure_keys"] <= 1 << 18 and n <= 1 << 18
                    and w["power_centers"] <= min(w["power_witnesses"],w["power_steps"])
                    and w["power_steps"] + w["spoke_steps"] <= 1 << 21, "power budget")
        same(e, profiles.setdefault(op, e), "inconsistent operator evidence")
    return len(events)


def identity(row, design):
    key = {k: design[k] for k in COMMON.split()}
    same({k: row[k] for k in key}, key, "slot and treatment order")


def check_call(q, s, d, cache, ordinal, case):
    exact(q, CALL)
    identity(q, d)
    same([q["cache"], q["ordinal"], q["case"]], [cache, ordinal, case], "call order")
    status = q["status"]
    require(status in EXCHANGE | ABORT | MISSING, "status")
    if status == "ok":
        require(q["reference"] in ("match","mismatch"), "complete grade")
    else:
        require(q["reference"] == ("unissued" if status == "unissued" else "incomplete"), "failure grade")
    verified = q["reference"] == "match"
    history = "agree" if verified else "disagree" if status == "ok" else "missing"
    same([q["verified"], q["historical"], q["attempted"], q["present"], q["session_healthy"]],
         [verified, history, status != "unissued", status == "ok", s["healthy"]], "decision flags")
    if s["status"] == "unissued":
        require(status == "unissued", "issued in absent session")
    if status in MISSING:
        require(s["status"] in NO_SESSION, "gap in closed session")
        require(all(q[k] is None for k in ("worker","cpu_us","native_ns","wall_ns","peak_bytes")),
                "unobserved clocks")
        return
    number(q["worker"], 1, 2658)
    number(q["cpu_us"])
    number(q["peak_bytes"], 0 if s["status"] in NO_SESSION else 1)
    if cache == "diagnostic":
        require(q["native_ns"] is None and q["wall_ns"] is None, "diagnostic timer")
    else:
        number(q["wall_ns"])
        if q["native_ns"] is None:
            require(status in ABORT or (q["mode"] == "http" and status in
                    {"oversized_bytes", "invalid_answer"}), "missing clock")
        else:
            number(q["native_ns"], 0, q["wall_ns"])
            require(status not in {"client_timeout", "transport_error"} and not
                    (status == "oversized_bytes" and q["mode"] == "http"), "aborted clock")
    if s["healthy"]:
        require(verified and q["worker"] == 1 and (cache == "diagnostic" or q["native_ns"] > 0),
                "unhealthy accepted call")


def check_session(s, d, local):
    exact(s, SESSION)
    identity(s, d)
    number(s["assigned"], len(local), len(local))
    state = s["status"]
    require(state in NO_SESSION | {"complete", "flagged"} and s["healthy"] is (state == "complete"),
            "session state")
    if state in NO_SESSION:
        fields = "workers startup_ns elapsed_ns outer_ns resident_before resident_after peak_bytes"
        require(all(s[x] is None for x in fields.split()), "partial session counters")
        suffix = False
        for q in local:
            require(not suffix or q["status"] == "unissued", "resumed partial session")
            suffix |= q["status"] in {"unissued", "unknown_after_stop", "torn_record"}
        return
    number(s["resident_before"], 0, 0)
    number(s["resident_after"], 0, 6457914)
    workers = number(s["workers"], 1, len(local))
    require(not s["healthy"] or workers == 1, "accepted restart")
    startup = number(s["startup_ns"])
    elapsed = number(s["elapsed_ns"], 1)
    number(s["outer_ns"], elapsed)
    peak = number(s["peak_bytes"], 1)
    require(startup + sum(q["wall_ns"] or 0 for q in local) <= elapsed, "session bracket")
    previous = high = 0
    aborted = False
    for q in local:
        worker = q["worker"]
        require(previous <= worker <= previous+1 and worker <= workers, "worker continuity")
        require(not aborted or worker > previous, "reusing aborted worker")
        aborted = q["status"] in ABORT or (q["mode"] == "http" and q["status"] == "oversized_bytes")
        high = number(q["peak_bytes"], high if worker == previous else 1, peak)
        previous = worker
    require(previous == workers, "unrecorded worker")


def validate(phase, packet):
    exact(packet, "status accepted stage reason sessions calls activation")
    if packet["status"] == "rejected":
        require(packet["reason"] in REASONS and packet["stage"] in STAGES, "failure category")
    else:
        require(packet["reason"] is None and packet["stage"] == "closed", "closure")
    sessions, calls, traces = (packet[k] for k in ("sessions", "calls", "activation"))
    require(all(type(v) is list for v in (sessions,calls,traces)), "observation array")
    diagnostic = phase == "diagnostic"
    design = [d for d in schedule() if d["phase"] == phase]
    require(len(sessions) == len(design) and len(calls) == (72 if diagnostic else 864)
            and len(traces) == (72 if diagnostic else 0), "assignment denominator")
    profiles = {}
    cursor = hits = 0
    missing = False
    for s,d in zip(sessions,design,strict=True):
        require(not missing or s["status"] == "unissued", "session after interruption")
        missing |= s["status"] in NO_SESSION
        start = cursor
        for cache in PASSES[phase]:
            for ordinal,case in enumerate(d["cases"], 1):
                q = calls[cursor]
                check_call(q,s,d,cache,ordinal,case)
                if diagnostic:
                    hits += admission(q,traces[cursor],profiles)
                cursor += 1
        check_session(s,d,calls[start:cursor])
    accepted = all(s["healthy"] for s in sessions)
    require(packet["status"] in {"complete","flagged","rejected"} and
            packet["accepted"] is accepted and (packet["status"] == "complete") == accepted,
            "acceptance")
    require(not missing or packet["status"] == "rejected", "unexplained gap")
    if diagnostic:
        require(accepted and hits == 12 and profiles.keys() == set(OPS.values()), "diagnostic approval")
