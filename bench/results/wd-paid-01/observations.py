"""Validate the public budget-activation projection. No worker or answer data is required."""
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIN = "b0499934c114d9b2c16e2acf0f9b0c66b1a9bf933a009e14a8bb3bede505855a"
ARMS = ("gate", "A", "B", "C", "D")
MODES = ("ids", "http")
STATUS = ("ok", "memory_limit", "oversized_rows", "oversized_bytes")
SOURCES = ("none", "jena", "earlier-hdt", "mapped-hdt", "derived-empty", "challenge")
CASES = ("multiple_bgps/171", "c2rpqs/273", "paths/201", "multiple_bgps/139", "c2rpqs/6",
         "c2rpqs/462", "c2rpqs/217", "paths/128", "c2rpqs/464", "c2rpqs/176", "c2rpqs/152")
GATE = tuple(CASES[0] if i == 18 else f"check-{i:02}" for i in range(1, 31))
COMMON = dict(chain="paid-pivots", product="anchors", sip="auto", anchor="frontier", crj="meeting",
              bridge="bits", support="bits", closed="components", disjoint="star-loop-guards", path_factor="both")
LIMITS = dict(cache_mb=6144, memory_mb=1024, cgroup_memory_mb=12288, timeout=60,
              grace=2, startup_timeout=300, max_rows=100000, max_bytes=33554432)
META = dict(format="wdbench-budget-activation-v1", worker="af6b086d68fb152a3ec3060cc2274d40ce92b28f",
            query_revision="6767ee2612ad0cde510c3e2791f4ad7acf7794ab", variant="derived-55-v1",
            triples=1253567798, known=1249, total=2658, blank_nodes="isolated-v1", rayon=4, stats=False,
            controls={"memory.max": 12 << 30, "memory.swap.max": 0, "memory.oom.group": 1}, limits=LIMITS)
PLANS = ("disjoint-star", "closed-components", "disjoint-loop-guards", "anchored-chain", "path-factor", "greedy")
CHAIN = "out work seeks probes seeds arrivals transfers staged_rows".split()
LOOP = "loop_counts loop_rows loop_loaded loop_examined loop_hits loop_skipped loop_seeks loop_bytes".split()
BATCH = "sources targets pairs events edges seeks rounds counts peak_bytes".split()


def check(ok, why):
    if not ok:
        raise ValueError(why)


def exact(row, keys):
    check(type(row) is dict and set(row) == set(keys), "unexpected or missing fields")


def count(x):
    check(type(x) is int and 0 <= x < 2**64, "unsigned counter")
    return x


def settings(arm):
    if arm == "gate":
        return {}
    result = COMMON.copy()
    if arm in ("A", "B"):
        result["crj_select"] = "bound"
    if arm in ("B", "D"):
        result["memory_chain"] = "paid-pivots"
    return result


def reference_map(refs):
    check(len(refs) == 41 and refs[17] == refs[30], "panel overlap")
    unique = {}
    for key, item in zip(GATE + CASES, refs, strict=True):
        exact(item, ("case", "source", "rows"))
        check(item["case"] == key and item["source"] in SOURCES, "reference order")
        check((item["rows"] is None) == (item["source"] == "none"), "reference availability")
        if item["rows"] is not None:
            check(count(item["rows"]) <= LIMITS["max_rows"], "reference length")
        unique[key] = item
    check(len(unique) == 40 and sum(unique[k]["rows"] is not None for k in GATE) == 14, "gate coverage")
    check(all(unique[k]["rows"] is not None for k in CASES), "diagnostic coverage")
    check(unique[CASES[0]]["rows"] == 0, "overlapping empty answer")
    return unique


def marker(trace, paid, row):
    """Keep a width-only plan distinct from a metered whole-result event."""
    exact(trace, ("error", "handoffs", "physical", "plans", "batches"))
    check(trace["error"] is None and trace["handoffs"] == [], "trace unavailable or handoff")
    plans = trace["plans"]
    check(type(plans) is dict and plans.keys() <= set(PLANS), "unexpected plan")
    check(all(count(v) for v in plans.values()), "empty plan record")
    check(all(type(trace[k]) is list and len(trace[k]) <= 1 for k in ("physical", "batches")), "event count")
    result = {k.replace("-", "_"): plans.get(k, 0) for k in PLANS}
    result.update(physical=0)
    result.update(dict.fromkeys(CHAIN + LOOP, 0))
    for event in trace["physical"]:
        exact(event, ("axis", "mode", "outcome", "counters"))
        kind = event["axis"], event["mode"], event["outcome"]
        c = event["counters"]
        if kind == ("chain", "paid-pivots", "Complete"):
            check(paid and result["anchored_chain"] == 1, "unauthorized or missing paid attempt")
            exact(c, CHAIN)
            visible = sum(count(c[k]) for k in CHAIN[2:])
            check(visible < count(c["work"]) <= 1 << 26, "unpaid or excess work")
            check(count(c["out"]) == c["staged_rows"] == row.get("typed_rows")
                  and c["out"] <= 100000, "staged rows must agree with the checked answer")
            result["physical"] = 3
        elif kind == ("disjoint", "1", "empty_star"):
            exact(c, ("out",))
            check(result["disjoint_star"] == 1 and row.get("typed_rows") == count(c["out"]) == 0, "star proof")
            result["physical"] = 1
        else:
            check(kind == ("disjoint", "loop-guards", "Exhausted"), "unexpected physical event")
            exact(c, LOOP)
            check(all(count(v) >= 0 for v in c.values()), "loop counters")
            check(result["disjoint_loop_guards"] == 1 and row.get("typed_rows") == 0, "loop proof")
            check(1 <= c["loop_counts"] <= 16 and c["loop_seeks"] <= 4096 and
                  c["loop_skipped"] <= c["loop_hits"] <= c["loop_examined"] ==
                  c["loop_loaded"] == c["loop_rows"] <= 1 << 24, "loop accounting")
            result["physical"] = 2
        result.update(c)
    result.update(batch=0, batch_rows=0)
    for b in trace["batches"]:
        flags = ("eligible", "fallback", "inverse", "plus")
        exact(b, ("strategy", "reason", "rows", *flags, *BATCH))
        check(b["strategy"] == "meeting" and all(b[k] is False for k in flags), "unexpected meeting state")
        check(all(count(b[k]) == 0 for k in BATCH), "work on a declined meeting batch")
        result["batch"] = ("unbound", "fixed").index(b["reason"]) + 1
        result["batch_rows"] = count(b["rows"])
    return result


def gauge(values, delta=False):
    suffix = "_delta" if delta else ""
    read = "read_bytes" + suffix
    events = ("max_events", "oom", "oom_kill")
    keys = {"current_bytes", "peak_bytes", "anon_bytes", "file_bytes", "pgmajfault" + suffix, read}
    exact(values, keys | {k + suffix for k in events})
    check(values[read] is None, "unavailable read counter")
    for key in keys - {read}:
        count(values[key])
    check(values["current_bytes"] <= values["peak_bytes"], "inconsistent worker peak")
    check(all(count(values[k + suffix]) == 0 for k in events), "group memory event")


def workers(session):
    samples = session["samples"]
    segment = 1
    for x in samples:
        check(count(x["start"]) == segment, "worker boundary")
        gauge(x["cgroup"], True)
        segment += int(x["status"] == "oversized_bytes")
    check(len(session["workers"]) == segment, "worker count")
    for i, w in enumerate(session["workers"], 1):
        exact(w, ("start", "reason", "exit", "ready", "final"))
        inside = [x for x in samples if x["start"] == i]
        check(inside and count(w["start"]) == i and w["exit"] == -15, "missing worker close")
        check(w["reason"] == ("oversized_bytes" if i < segment else "complete"), "restart reason")
        gauge(w["ready"])
        gauge(w["final"])
        peaks = [w["ready"]["peak_bytes"], *(x["cgroup"]["peak_bytes"] for x in inside), w["final"]["peak_bytes"]]
        check(peaks == sorted(peaks), "decreasing worker peak")
    return segment


def grade(row, ref, mode, gate):
    fields = {"case", "reference", "start", "status", "cgroup"}
    if not gate:
        fields.add("trace")
    status = row["status"]
    check(row["case"] == ref["case"], "case order")
    check(row["reference"] == ("match" if status == "ok" else "incomplete"), "grade")
    if status == "ok":
        fields.update(("bytes", "typed_rows"))
        check(count(row["typed_rows"]) == ref["rows"], "V3 length")
        if mode == "ids":
            fields.add("id_rows")
            check(count(row["id_rows"]) == ref["rows"], "native result length")
    elif status == "memory_limit":
        if mode == "http":
            fields.add("http_status")
            check(row["http_status"] == 503, "HTTP memory refusal")
    elif gate and status == "oversized_rows":
        key = "observed_rows" if mode == "http" else "id_rows"
        fields.add(key)
        check(count(row[key]) > LIMITS["max_rows"], "row limit")
        if mode == "http":
            fields.add("bytes")
    elif gate and status == "oversized_bytes" and mode == "http":
        fields.update(("aborted", "worker_exit"))
        check(row["aborted"] is True and row["worker_exit"] is None, "byte refusal")
    else:
        raise ValueError("unexpected outcome")
    exact(row, fields)
    if "bytes" in fields:
        check(0 < count(row["bytes"]) <= LIMITS["max_bytes"], "response size")
    return dict(worker=row["start"], source=SOURCES.index(ref["source"]), outcome=STATUS.index(status),
                matched_rows=row.get("typed_rows", -1))


def project(data):
    exact(data, (*META, "refs", "sessions"))
    check(json.dumps({k: data[k] for k in META}, sort_keys=True) == json.dumps(META, sort_keys=True), "protocol")
    refs = reference_map(data["refs"])
    sessions, calls, markers = [], [], []
    for index, s in enumerate(data["sessions"], 1):
        exact(s, ("arm", "mode", "options", "checked_budget", "cold_files", "workers", "samples"))
        arm, mode = s["arm"], s["mode"]
        gate = arm == "gate"
        check(s["options"] == settings(arm) and s["checked_budget"] is (not gate), "treatment control")
        label = dict(session=index, arm=ARMS.index(arm), http=MODES.index(mode))
        n = 30 if gate else 11
        check(count(s["cold_files"]) == 6 and len(s["samples"]) == n, "session roster")
        starts = workers(s)
        sessions.append(dict(**label, attempts=n, workers=starts, cold_files=s["cold_files"], oom=0))
        for i, (key, row) in enumerate(zip(GATE if gate else CASES, s["samples"], strict=True), 1):
            slot = dict(**label, slot=i)
            calls.append(dict(**slot, **grade(row, refs[key], mode, gate)))
            if not gate:
                markers.append(dict(**slot, **marker(row["trace"], "memory_chain" in s["options"], row)))
    return dict(sessions=sessions, attempts=calls, markers=markers)


def read():
    raw = (ROOT / "observations.json.gz").read_bytes()
    check(sha256(raw).hexdigest() == PIN, "changed public projection")
    return json.loads(gzip.decompress(raw))
