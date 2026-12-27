"""Closed, path-free schema for the ten-case WDBench timing panel."""
from hashlib import sha256
import json

POLICIES = ("baseline", "forward", "heuristic", "meeting", "reverse", "paired", "independent")
MODES = ("ids", "http")
CACHES = ("cold", "repeat")
BLOCKS = range(7)
CASES = tuple(f"c2rpqs/{i}" for i in (234, 129, 133, 125, 126, 143, 124, 132, 127, 123))
CONTROLS = {"memory.max": 12 << 30, "memory.swap.max": 0, "memory.oom.group": 1}
# MANIFEST, dictionary.unified, osp, pos, pso, spo, in this order.
PAGES = (1, 753462, 1277009, 1153139, 1390433, 1883870)
PIPE = {"ok", "timeout", "memory_limit", "unsupported", "syntax", "storage_error",
        "unexpected_result", "error", "oversized_rows", "oversized_bytes"}
BODY = {"ok", "invalid_answer", "unsupported_bnode", "oversized_rows"}
ABORTS = {"client_timeout", "transport_error", "worker_oom"}
SNAP = {"current_bytes", "peak_bytes", "anon_bytes", "file_bytes"}
EVENTS = {"pgmajfault", "read_bytes", "max_events", "oom", "oom_kill"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def natural(n, low=0, high=(1 << 63) - 1):
    require(type(n) is int and low <= n <= high, "expected bounded integer")
    return n


def exact(d, keys):
    require(type(d) is dict and d.keys() == set(keys), "unexpected fields")


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate key")
    return d


def nonfinite(_):
    raise ValueError("nonfinite number")


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)


def encoded(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def equal(observed, wanted, why):
    require(encoded(observed) == encoded(wanted), why)


def schedule(block):
    natural(block, 0, 6)
    for j in range(7):
        for mode in (MODES[::-1] if block % 2 else MODES):
            k = (j + block) if mode == "ids" else (10 - j + block)
            yield POLICIES[k % 7], mode


def sessions(block):
    for arm, (policy, mode) in enumerate(schedule(block)):
        for i, cache in enumerate(CACHES):
            yield dict(block=block, position=arm * 2 + i, slot=arm // 2, policy=policy,
                       mode=mode, cache=cache)


def check_snapshot(s, *, delta):
    suffix = "_delta" if delta else ""
    exact(s, SNAP | {k + suffix for k in EVENTS})
    for k, n in s.items():
        optional = k in ("pgmajfault", "read_bytes") or k.endswith("_delta")
        if not (optional and n is None):
            natural(n)


def check_sample(r, case, mode):
    primary = mode + "_ns"
    fields = {"mode", "case", "start", "status", "wall_ns", "cgroup", "reference"}
    require(type(r) is dict and fields <= r.keys(), "minimal fields")
    require(r["mode"] == mode and r["case"] == case, "query or mode order")
    natural(r["start"], 1, 10)
    natural(r["wall_ns"])
    check_snapshot(r["cgroup"], delta=True)
    status = r["status"]
    require(status in PIPE | BODY | ABORTS, "unknown outcome")
    aborted = "aborted" in r
    if aborted:
        require(r["aborted"] is True and
                (status in ABORTS or (mode == "http" and status == "oversized_bytes")),
                "bad abort")
        fields.update(("aborted", "worker_exit"))
        if r["worker_exit"] is not None:
            natural(r["worker_exit"], -255, 255)
    else:
        require(status not in ABORTS, "missing abort")
    body = "bytes" in r
    if body:
        require(status in BODY and not aborted, "body on failed exchange")
        natural(r["bytes"], int(status == "ok"), 536870912)
        fields.add("bytes")
        if status == "oversized_rows":
            natural(r["observed_rows"], 1000001)
            fields.add("observed_rows")
    elif status in ("ok", "unsupported_bnode") or (mode == "ids" and status == "invalid_answer"):
        raise ValueError("missing checked body")
    if status == "ok":
        require(r["reference"] in ("match", "mismatch"), "incomplete success")
        natural(r["typed_rows"], 0, 1000000)
        fields.add("typed_rows")
        if "blank_nodes" in r:
            natural(r["blank_nodes"], 1)
            fields.add("blank_nodes")
    else:
        require(r["reference"] == "incomplete", "verified failure")
    # Pipe errors still have an engine clock. An HTTP non-200 has an
    # exchange clock and status. Early aborts can have no primary at all.
    if primary in r:
        fields.add(primary)
        natural(r[primary], 0, r["wall_ns"])
    if mode == "ids":
        if not aborted:
            require(primary in r, "missing embedded duration")
        if body or status in ("oversized_bytes", "oversized_rows") or "id_rows" in r:
            fields.add("id_rows")
            natural(r["id_rows"])
            require(body or status in ("oversized_bytes", "oversized_rows", "worker_oom"),
                    "unexpected pipe rows")
            if status == "ok":
                require(r["id_rows"] == r["typed_rows"], "pipe/typed count")
    elif "http_status" in r:
        fields.add("http_status")
        code = natural(r["http_status"], 100, 999)
        require(code != 200 and primary in r and not body, "unrecognized HTTP response")
        expected = {400: {"syntax"}, 500: {"storage_error"}, 501: {"unsupported"},
                    503: {"timeout", "memory_limit", "error"}}.get(code, {"error"})
        require(status in expected | {"worker_oom"}, "HTTP status")
    elif body:
        require(primary in r, "missing HTTP duration")
    else:
        require(aborted or status == "invalid_answer", "missing HTTP response")
        if status == "invalid_answer":
            require(primary not in r, "invalid content-type clock")
    if aborted and status != "worker_oom":
        require(primary not in r, "aborted exchange has a final timer")
    exact(r, fields)


def check_workers(workers, rows, mode):
    require(type(workers) is list and 1 <= len(workers) <= len(CASES), "worker denominator")
    require([r["start"] for r in rows] == sorted(r["start"] for r in rows), "start order")
    require({r["start"] for r in rows} == set(range(1, len(workers) + 1)), "worker gaps")
    for i, worker in enumerate(workers, 1):
        exact(worker, ("mode", "start", "reason", "worker_exit", "controls", "ready", "final"))
        require(worker["mode"] == mode and natural(worker["start"]) == i, "worker association")
        natural(worker["worker_exit"], -255, 255)
        equal(worker["controls"], CONTROLS, "worker memory controls")
        for label in ("ready", "final"):
            check_snapshot(worker[label], delta=False)
        group = [r for r in rows if r["start"] == i]
        require(not any("aborted" in r for r in group[:-1]), "worker reused after abort")
        tail = group[-1]
        if worker["final"]["oom_kill"]:
            expected = "worker_oom"
        elif tail.get("aborted"):
            expected = tail["status"]
        elif i < len(workers):
            expected = "exited_between_requests"
        else:
            expected = "complete"
        require(worker["reason"] == expected, "worker terminal reason")
        # A previously collected exit code cannot change at reap.
        if tail.get("worker_exit") is not None:
            require(tail["worker_exit"] == worker["worker_exit"], "worker exit disagreement")
        if tail["status"] == "worker_oom":
            require(worker["final"]["oom_kill"] > 0, "worker OOM without kill")


def check_session(s, identity, *, standalone=False):
    exact(s, identity.keys() | {"elapsed_ns", "utc_span_s", "before", "after", "gap_ns",
                                "advice", "before_ns", "after_ns", "rc", "workers", "samples", "peer"})
    equal({k: s[k] for k in identity}, identity, "assignment")
    for label in ("before", "after"):
        pages = s[label]
        require(type(pages) is list and len(pages) == len(PAGES), "page vector")
        for n, limit in zip(pages, PAGES):
            natural(n, 0, limit)
        natural(s[label + "_ns"])
    require(s["advice"] is (s["cache"] == "cold"), "eviction schedule")
    require(not s["advice"] or sum(s["before"]) == 0, "cold start residency")
    if identity["position"] and not standalone:
        natural(s["gap_ns"])
    else:
        require(s["gap_ns"] is None, "first gap")
    natural(s["elapsed_ns"], 1)
    natural(s["utc_span_s"])
    require(s["elapsed_ns"] >= (s["utc_span_s"] - 1) * 10**9, "UTC interval exceeds bracket")
    rows = s["samples"]
    require(type(rows) is list and len(rows) == len(CASES), "query denominator")
    for q, r in zip(CASES, rows):
        check_sample(r, q, s["mode"])
    check_workers(s["workers"], rows, s["mode"])
    require(sum(r["wall_ns"] for r in rows) <= s["elapsed_ns"], "query walls exceed session")
    equal(s["rc"], int(any(r["reference"] == "mismatch" for r in rows)), "session status")


def check_panel(panel):
    expected = [s for block in BLOCKS for s in sessions(block)]
    require(type(panel) is list and len(panel) == len(expected), "all seven complete blocks required")
    for s, plan in zip(panel, expected):
        check_session(s, plan)
    by_key = {(s["block"], s["policy"], s["mode"], s["cache"]): s for s in panel}
    for s in panel:
        b, p, m, c = (s[k] for k in ("block", "policy", "mode", "cache"))
        peers = {}
        if c == "repeat":
            peers["cold"] = by_key[b, p, m, "cold"]
        if m == "http":
            peers["ids"] = by_key[b, p, "ids", c]
        exact(s["peer"], peers.keys())
        for name, left in peers.items():
            grades = s["peer"][name]
            require(type(grades) is list and len(grades) == len(CASES), "peer denominator")
            for a, z, grade in zip(left["samples"], s["samples"], grades):
                refs = {a["reference"], z["reference"]}
                if "incomplete" in refs:
                    allowed = {"incomplete"}
                elif refs == {"match"}:
                    allowed = {"agree"}
                elif refs == {"mismatch"}:
                    allowed = {"mismatch", "agree"}
                else:
                    allowed = {"mismatch"}
                require(grade in allowed, "peer grade")
                if grade == "agree":
                    require(a["typed_rows"] == z["typed_rows"], "peer cardinalities")
    for i in range(len(CASES)):
        agreed = {s["samples"][i]["typed_rows"] for s in panel
                  if s["samples"][i]["reference"] == "match"}
        require(len(agreed) <= 1, "multiple verified cardinalities for a case")
