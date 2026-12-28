"""Closed, graph-free Sat8 session projection. See README for upstream schema hashes."""
from hashlib import sha256
import json
import os
import re
import stat

ARMS = ("main-meeting", "meeting", "calibrated0-meeting", "calibrated-meeting",
        "concave-meeting", "saturated-meeting", "plateau4-meeting", "plateau2-meeting")
LENGTHS = (9, 189, 234, 209, 21220, 709993, 0, 198, 10, 13)
MODES = ("ids", "http")
CACHES = ("cold", "repeat")
BLOCKS = range(len(ARMS))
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


def order(block):
    """Rotate the even Williams square. Mirror the HTTP order and shift it by three."""
    natural(block, 0, len(ARMS)-1)
    square = (0, 1, 7, 2, 6, 3, 5, 4)
    for i in range(len(ARMS)):
        for mode in (MODES[::-1] if block % 2 else MODES):
            offset = square[i] if mode == "ids" else square[-1-i] + 3
            yield ARMS[(block + offset) % len(ARMS)], mode


def assignments(block):
    for i, (policy, mode) in enumerate(order(block)):
        for j, cache in enumerate(CACHES):
            yield dict(block=block, position=2*i + j, slot=i//2, policy=policy, mode=mode, cache=cache)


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


def validate_session(record, assignment):
    exact(record, assignment.keys() | {"elapsed_ns", "bracket_ns", "before", "after", "gap_ns",
                                        "advice", "before_ns", "after_ns", "rc", "workers",
                                        "samples", "peer"})
    equal({k: record[k] for k in assignment}, assignment, "assignment")
    for label in ("before", "after"):
        pages = record[label]
        require(type(pages) is list and len(pages) == len(PAGES), "page vector")
        for n, limit in zip(pages, PAGES):
            natural(n, 0, limit)
        natural(record[label + "_ns"])
    require(record["advice"] is (record["cache"] == "cold"), "eviction schedule")
    require(not record["advice"] or sum(record["before"]) == 0, "cold start residency")
    if record["position"]:
        natural(record["gap_ns"])
    else:
        require(record["gap_ns"] is None, "first gap")
    natural(record["elapsed_ns"], 1)
    natural(record["bracket_ns"], record["elapsed_ns"])
    rows = record["samples"]
    require(type(rows) is list and len(rows) == len(CASES), "query denominator")
    for q, r in zip(CASES, rows):
        check_sample(r, q, record["mode"])
    check_workers(record["workers"], rows, record["mode"])
    for worker in record["workers"]:
        group = [r["cgroup"] for r in rows if r["start"] == worker["start"]]
        start, end = worker["ready"], worker["final"]
        peaks = [start["peak_bytes"], *(r["peak_bytes"] for r in group), end["peak_bytes"]]
        require(peaks == sorted(peaks), "worker high water mark")
        for key in ("max_events", "oom", "oom_kill"):
            deltas = [r[key + "_delta"] for r in group]
            require(start[key] + sum(v for v in deltas if v is not None) <= end[key], "counter drift")
    require(sum(r["wall_ns"] for r in rows) <= record["elapsed_ns"], "query walls exceed session")
    equal(record["rc"], int(any(r["reference"] == "mismatch" for r in rows)), "session status")


def check_block(panel, block):
    wanted = list(assignments(block))
    require(type(panel) is list and len(panel) == len(wanted), "complete block required")
    for record, assignment in zip(panel, wanted):
        validate_session(record, assignment)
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


def check_panel(panel):
    span = len(ARMS) * len(MODES) * len(CACHES)
    require(type(panel) is list and len(panel) == len(BLOCKS) * span, "expected eight blocks")
    for i in BLOCKS:
        check_block(panel[i*span:(i+1)*span], i)
    # The V3 grades are recorded facts. Only the row counts are independently visible.
    cardinalities = LENGTHS
    for record in panel:
        for sample, length in zip(record["samples"], cardinalities, strict=True):
            if sample["reference"] == "match":
                equal(sample["typed_rows"], length, "V3 length")


MAX_SIZE = 32 << 20
NAMES = frozenset((*ARMS, *MODES, *CACHES, *CASES,
                   *ABORTS, *BODY, *PIPE, "match", "mismatch", "incomplete",
                   "agree", "complete", "exited_between_requests"))

# Every name carried over from the independently graded input must also be
# approved here. In particular a new diagnostic field needs explicit review.
KEYS = frozenset((
    "policy", "mode", "cache", "block", "position", "slot", "advice", "rc",
    "elapsed_ns", "bracket_ns", "before", "before_ns", "after", "after_ns",
    "gap_ns", "peer", "cold", "ids", "workers", "samples",
    "case", "start", "status", "wall_ns", "cgroup", "reference", "aborted",
    "worker_exit", "bytes", "observed_rows", "typed_rows", "blank_nodes",
    "ids_ns", "http_ns", "id_rows", "http_status", "controls", "reason",
    "ready", "final", *SNAP, *EVENTS, *(e + "_delta" for e in EVENTS), *CONTROLS,
))


def project(value):
    """Closed vocabulary in addition to the contextual schema and type checks."""
    if type(value) is dict:
        require(value.keys() <= KEYS, "unapproved field")
        return {k: project(v) for k, v in value.items()}
    if type(value) is list:
        return list(map(project, value))
    if type(value) is str:
        require(value in NAMES, "unapproved name")
    else:
        require(value is None or type(value) in (int, bool), "unapproved scalar")
    return value


def hexdigest(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value)
            and len(set(value)) > 1, "invalid SHA-256")
    return value


def read_bytes(path, limit, expected=None):
    """Read one bounded regular file, rejecting symlinks even at open time."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "file extent")
        raw = stream.read(limit + 1)
        require(len(raw) == info.st_size, "file changed during read")
    if expected is not None:
        require(digest(raw) == hexdigest(expected), "file seal")
    return raw


def canonical(raw):
    value = decode(raw)
    require(encoded(value) == raw, "noncanonical JSON")
    return value


def json_lines(raw, count):
    require(raw.endswith(b"\n") and raw.count(b"\n") == count, "JSONL extent")
    return [canonical(line+b"\n") for line in raw[:-1].split(b"\n")]


def sanitized(raw, sha):
    require(0 < len(raw) <= MAX_SIZE and digest(raw) == hexdigest(sha), "session digest")
    panel = [project(s) for s in json_lines(raw, 256)]
    check_panel(panel)
    for s in panel:
        require(s["bracket_ns"] >= s["elapsed_ns"] + 2, "clock nesting")
        require(s["position"] == 0 or s["gap_ns"] > 0, "overlapping sessions")
    return panel


def read(path, sha):
    """Return the 256 ordered session dictionaries after validating the entire file."""
    return sanitized(read_bytes(path, MAX_SIZE), sha)
