"""Read the fixed public WDBench projection. No worker, raw trace or answer input is required."""
import gzip
from hashlib import sha256
import json

PIN = "b3d9d593f38e67cc8828e261fb74e81f2c580ce7a61c4fc68c763de62da7c4f0"
MODES = ("ids", "http")
CASES = ("multiple_bgps/171", "c2rpqs/273", "paths/201", "multiple_bgps/139",
         "c2rpqs/6", "c2rpqs/462", "c2rpqs/217", "paths/128", "c2rpqs/464",
         "c2rpqs/176", "c2rpqs/152")
PREFLIGHT = tuple(CASES[0] if i == 18 else f"check-{i:02}" for i in range(1, 31))
FIXED = dict(chain="paid-pivots", product="anchors", sip="auto", anchor="frontier", crj="meeting")
EXTRA = dict(support="bits", bridge="bits", closed="components", crj_select="bound",
             path_factor="both", disjoint="1")
SWITCHES = tuple(k.replace("_", "-") for k in EXTRA)
LIMITS = dict(cache_mb=6144, memory_mb=1024, cgroup_memory_mb=12288, timeout=60,
              grace=2, startup_timeout=300, max_rows=100000, max_bytes=33554432)
META = dict(format="wdbench-guard-observations-v1", source="ca204fa03acc0bff5975853b8c6246611ddd4445",
            triples=1253567798, reference="V3", variant="derived-55-v1", checks="isolated-v1",
            rayon=4, stats=False, page_bytes=4096, limits=LIMITS,
            controls={"memory.max": 12 << 30, "memory.swap.max": 0, "memory.oom.group": 1},
            file_bytes=[170, 3086177252, 5230626183, 4723253938, 5695211725, 7716328826])


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact(obj, fields):
    require(isinstance(obj, dict) and obj.keys() == set(fields), "unexpected fields")


def count(n):
    require(type(n) is int and 0 <= n < 2**64, "expected an unsigned counter")
    return n


def policies():
    options = {"P": FIXED, "X": FIXED | EXTRA}
    for name, key in zip(SWITCHES, EXTRA, strict=True):
        options["P+" + name] = FIXED | {key: EXTRA[key]}
        options["X-" + name] = FIXED | {k: v for k, v in EXTRA.items() if k != key}
    options["X-combined"] = FIXED | EXTRA | {"disjoint": "star-loop-guards"}
    return options


def schedule():
    yield "ids", "gate", {}
    yield "http", "gate", {}
    arms = policies()
    for left, right in zip(arms, reversed(arms), strict=True):
        yield "ids", left, arms[left]
        yield "http", right, arms[right]


def check_trace(t, settings):
    """Validate the marker types present in this release, including empty plan maps."""
    exact(t, ("error", "plans", "handoffs", "physical", "batches"))
    require(t["error"] is None and t["handoffs"] == [], "unavailable trace or unexpected handoff")
    plans = t["plans"]
    labels = {"greedy", "anchored-chain", "closed-components", "path-factor",
              "disjoint-star", "disjoint-loop-guards"}
    require(isinstance(plans, dict) and plans.keys() <= labels and all(count(v) > 0 for v in plans.values()), "plan counts")
    require(all(isinstance(t[k], list) for k in ("batches", "physical")), "trace records")
    for b in t["batches"]:
        flags = ("eligible", "fallback", "inverse", "plus")
        numbers = "rows sources targets pairs events edges seeks rounds counts peak_bytes".split()
        exact(b, ("strategy", "reason", *flags, *numbers))
        require(b["strategy"] == "meeting" and b["reason"] in ("fixed", "unbound"), "batch route")
        require(all(type(b[k]) is bool for k in flags), "batch flags")
        for k in numbers:
            count(b[k])
        require(b["edges"] <= b["events"], "edge accounting")
    seen = {"disjoint-star": 0, "disjoint-loop-guards": 0}
    for event in t["physical"]:
        exact(event, ("axis", "mode", "outcome", "counters"))
        require(event["axis"] == "disjoint" and "disjoint" in settings, "unrequested proof")
        c = event["counters"]
        require(isinstance(c, dict), "proof counters")
        for value in c.values():
            count(value)
        if event["mode"] == "1":
            require(event["outcome"] == "empty_star" and c == {"out": 0}, "star proof")
            seen["disjoint-star"] += 1
        else:
            require(settings["disjoint"] == "star-loop-guards" and event["mode"] == "loop-guards"
                    and event["outcome"] == "Exhausted", "loop proof")
            exact(c, {"loop_" + k for k in "counts rows loaded examined hits skipped seeks bytes".split()})
            require(1 <= c["loop_counts"] <= 16 and c["loop_seeks"] <= 4096, "loop limits")
            require(c["loop_skipped"] <= c["loop_hits"] <= c["loop_examined"] <= c["loop_loaded"]
                    <= c["loop_rows"] <= 1 << 24 and c["loop_examined"] == c["loop_rows"], "loop work")
            seen["disjoint-loop-guards"] += 1
    require(all(plans.get(label, 0) == n for label, n in seen.items()), "proof/plan counts")


def check_row(r, case, mode, settings):
    fields = {"case", "start", "status", "reference", "aborted", "cgroup"}
    status = r["status"]
    require(r["case"] == case and count(r["start"]) > 0, "case or worker order")
    require(r["aborted"] is (status == "oversized_bytes"), "abort classification")
    if settings:
        fields.add("trace")
        check_trace(r["trace"], settings)
    require(r["reference"] == ("match" if status == "ok" else "incomplete"), "recorded grade")
    if status == "ok":
        fields.update(("bytes", "typed_rows"))
        require(0 < count(r["bytes"]) <= LIMITS["max_bytes"]
                and count(r["typed_rows"]) <= LIMITS["max_rows"], "result cap")
        if mode == "ids":
            fields.add("id_rows")
            require(count(r["id_rows"]) == r["typed_rows"], "ID count")
    elif status == "memory_limit":
        if mode == "http":
            fields.add("http_status")
            require(r["http_status"] == 503, "HTTP memory status")
    elif not settings and status == "oversized_rows":
        key = "id_rows" if mode == "ids" else "observed_rows"
        fields.add(key)
        require(count(r[key]) > LIMITS["max_rows"], "row refusal")
        if mode == "http":
            fields.add("bytes")
            require(0 < count(r["bytes"]) <= LIMITS["max_bytes"], "oversized response")
    elif not settings and mode == "http" and status == "oversized_bytes":
        fields.add("worker_exit")
        require(r["worker_exit"] is None or r["worker_exit"] == -15, "abort code")
    else:
        raise ValueError("unexpected status")
    exact(r, fields)


def check_gauge(g, delta=False):
    suffix = "_delta" if delta else ""
    fields = {"current_bytes", "anon_bytes", "file_bytes", "peak_bytes"}
    fields.update(k + suffix for k in ("pgmajfault", "read_bytes", "max_events", "oom", "oom_kill"))
    exact(g, fields)
    require(g["read_bytes" + suffix] is None, "unreported I/O")
    for k in fields - {"read_bytes" + suffix}:
        count(g[k])
    require(g["current_bytes"] <= g["peak_bytes"], "worker peak")


def check_workers(s):
    rows, workers = s["samples"], s["workers"]
    start = 1
    for r in rows:
        require(r["start"] == start, "worker boundary")
        check_gauge(r["cgroup"], delta=True)
        start += int(r["aborted"])
    require(len(workers) == start, "worker roster")
    for i, w in enumerate(workers, 1):
        exact(w, ("start", "reason", "exit", "ready", "final"))
        group = [r for r in rows if r["start"] == i]
        require(group and count(w["start"]) == i and w["exit"] == -15, "worker assignment")
        require(w["reason"] == ("oversized_bytes" if group[-1]["aborted"] else "complete"), "worker end")
        check_gauge(w["ready"])
        check_gauge(w["final"])
        peaks = [w["ready"]["peak_bytes"], *(r["cgroup"]["peak_bytes"] for r in group), w["final"]["peak_bytes"]]
        require(peaks == sorted(peaks), "worker high-water mark")
        for k in ("oom", "oom_kill", "max_events"):
            tracked = w["ready"][k] + sum(r["cgroup"][k + "_delta"] for r in group)
            require(tracked <= w["final"][k], "worker event accounting")


def validate(obj):
    exact(obj, (*META, "sessions"))
    header = {k: obj[k] for k in META}
    require(json.dumps(header, sort_keys=True) == json.dumps(META, sort_keys=True), "experimental controls")
    cells = {}
    for s, (mode, arm, settings) in zip(obj["sessions"], schedule(), strict=True):
        fields = {"arm", "mode", "settings", "rc", "before", "after", "samples", "workers"}
        exact(s, fields | ({"typed_comparison"} if mode == "http" else set()))
        require((s["mode"], s["arm"], s["settings"], count(s["rc"])) == (mode, arm, settings, 0),
                "session schedule or settings")
        for before, after, size in zip(s["before"], s["after"], META["file_bytes"], strict=True):
            require(count(before) == 0 and count(after) <= (size + 4095) // 4096, "page census")
        cases = CASES if settings else PREFLIGHT
        for r, case in zip(s["samples"], cases, strict=True):
            check_row(r, case, mode, settings)
        check_workers(s)
        if arm == "gate":
            verified = sum(r["reference"] == "match" and r["case"] != CASES[0] for r in s["samples"])
            require(verified == 13, "preflight admission")
        cells[mode, arm] = s
    for arm in ("gate", *policies()):
        left, right = cells["ids", arm], cells["http", arm]
        for a, b, grade in zip(left["samples"], right["samples"], right["typed_comparison"], strict=True):
            complete = a["reference"] == b["reference"] == "match"
            require(grade == ("agree" if complete else "incomplete"), "recorded agreement")
            if complete:
                require(a["typed_rows"] == b["typed_rows"], "paired row counts")
            if arm != "gate":
                require(a["status"] == b["status"] and a["trace"] == b["trace"], "unequal diagnostic lanes")
    lengths = {}
    for s in cells.values():
        for r in s["samples"]:
            if r["reference"] == "match":
                require(lengths.setdefault(r["case"], r["typed_rows"]) == r["typed_rows"],
                        "inconsistent matched lengths across settings")
    return cells


def read(raw):
    require(sha256(raw).hexdigest() == PIN, "projection digest")
    content = gzip.decompress(raw)
    data = json.loads(content)
    require(content == json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n",
            "noncanonical projection")
    return validate(data)
