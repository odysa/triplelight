"""Validate the frozen projection without a graph, event tapes or execution."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIN = "64138c552c81c9f6921bc74c04d3cf7c30bd21594c97d4b8b24d54f9fc78d01b"
ORDER = (
    "observe-ids meeting-http forward-ids independent-http reverse-ids paired-http heuristic-ids "
    "heuristic-http paired-ids reverse-http independent-ids forward-http meeting-ids observe-http"
).split()
# Public query ordinal -> input rows, distinct sources, targets, pairs, matched rows, response bytes.
CASES = {
    234: (1230, 1, 1176, 1176, 9, 1328),
    129: (2903812, 63, 98, 483, 189, 53123),
    133: (3090498, 69, 107, 532, 234, 65747),
    125: (2986562, 65, 99, 494, 209, 58724),
    126: (21252, 20, 21, 72, 21220, 5883715),
    143: (15207731, 16096, 16096, 413014, None, None),
    124: (2717, 11, 12, 28, 0, 65),
    132: (2969038, 65, 99, 494, 198, 55647),
    127: (21252, 21, 20, 72, 10, 2876),
    123: (22966, 21, 23, 78, 13, 3709),
}
DEMAND = ("rows", "sources", "targets", "pairs")
WORK = ("events", "edges", "seeks", "rounds", "counts")
CLOCKS = ("scheduler_ns", "probe_ns")
COUNTERS = (*DEMAND, *WORK, "peak_bytes", *CLOCKS)
CONTROL = {"memory.max": 12884901888, "memory.swap.max": 0, "memory.oom.group": 1}
BASE_DIM = ("current_bytes", "peak_bytes", "anon_bytes", "file_bytes")
INCREMENTS = ("pgmajfault", "read_bytes", "max_events", "oom", "oom_kill")


def check(ok, name):
    if not ok:
        raise ValueError(name)


def uint(x):
    return type(x) is int and x >= 0


def snapshot(z, delta=False, known=False):
    tail = "_delta" if delta else ""
    keys = set(BASE_DIM) | {k + tail for k in INCREMENTS}
    absent = "read_bytes" + tail
    check(
        set(z) == keys and z[absent] is None and all(uint(z[k]) for k in keys - {absent}), "cgroup snapshot"
    )
    check(z["oom" + tail] == z["oom_kill" + tail] == 0, "worker OOM")
    if known:
        check(
            (z["current_bytes"], z["peak_bytes"]) == (1228247040, 1228177408), "recorded memory inversion"
        )
    else:
        check(z["current_bytes"] <= z["peak_bytes"], "unexpected memory inversion")


def workers(p, restart):
    segments = p["workers"]
    check(len(segments) == 1 + restart, "restart count")
    for index, group in enumerate(segments, 1):
        check(
            set(group) == {"mode", "start", "reason", "worker_exit", "controls", "ready", "final"}
            and group["mode"] == p["mode"]
            and group["start"] == index
            and group["controls"] == CONTROL,
            "segment controls",
        )
        reason = "oversized_bytes" if restart and index == 1 else "complete"
        check(group["reason"] == reason and group["worker_exit"] == -15, "segment closure")
        snapshot(group["ready"], known=(p["policy"] == "meeting" and p["mode"] == "http" and index == 2))
        snapshot(group["final"])


def residency(states):
    fields = {
        "page_size",
        "files",
        "advise_requested",
        "bytes_after_advice",
        "observed_cold",
        "observed_resident",
    }
    check(len(states) == 2, "page snapshot count")
    sizes = []
    for i, z in enumerate(states):
        check(
            set(z) == fields
            and z["page_size"] == 4096
            and z["advise_requested"] is (i == 0)
            and z["bytes_after_advice"] == (0 if i == 0 else None),
            "page controls",
        )
        files = z["files"]
        check(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}, "file roster")
        for row in files.values():
            check(
                set(row) == {"bytes", "pages", "resident"}
                and all(map(uint, row.values()))
                and row["resident"] <= row["pages"] == (row["bytes"] + 4095) // 4096,
                "page footprint",
            )
        resident = sum(x["resident"] for x in files.values())
        check(
            z["observed_cold"] is (resident == 0)
            and z["observed_resident"] is (resident == sum(x["pages"] for x in files.values()))
            and (i or resident == 0),
            "page state",
        )
        sizes.append({k: x["bytes"] for k, x in files.items()})
    check(sizes[0] == sizes[1], "file size")
    return sizes[0]


def outcome(mode, policy, q):
    if q != 143:
        return "ok"
    if policy == "observe":
        return "timeout"
    return "oversized_rows" if mode == "ids" else "oversized_bytes"


def sample(r, mode, policy, q, seat, restart):
    expected = outcome(mode, policy, q)
    check(r["case"] == f"c2rpqs/{q}" and r["mode"] == mode and r["status"] == expected, "case assignment")
    check(type(r["start"]) is int and r["start"] == 1 + int(restart and seat > 5), "segment assignment")
    snapshot(r["cgroup"], True)
    extra = {}
    if expected == "ok":
        n, size = CASES[q][-2:]
        extra.update(result_rows=n, bytes=size)
        if mode == "ids":
            extra["id_rows"] = n
    elif expected == "oversized_rows":
        extra["id_rows"] = 709993
    elif expected == "oversized_bytes":
        extra.update(aborted=True, worker_exit=None)
    elif mode == "http":
        extra["http_status"] = 503
    check(
        set(r) == set("case mode status start reference cgroup trace".split()) | set(extra), "sample fields"
    )
    check(
        all(type(r[k]) is type(v) and r[k] == v for k, v in extra.items())
        and r["reference"] == ("match" if expected == "ok" else "incomplete"),
        "assignment outcome",
    )
    t = r["trace"]
    check(
        set(t) == {"plans", "handoffs", "batches", "error"}
        and t["error"] is None
        and t["handoffs"] == []
        and t["plans"] == {"greedy": 2 if q in (123, 124) else 1},
        "trace shape",
    )
    check(len(t["batches"]) == 1 + (q == 125), "dispatch denominator")
    for i, b in enumerate(t["batches"]):
        check(
            set(b) == set(COUNTERS) | {"strategy", "eligible", "fallback", "reason", "plus", "inverse"}
            and all(uint(b[k]) for k in COUNTERS),
            "batch counters",
        )
        check(
            b["strategy"] == policy
            and b["eligible"] is (i == 0)
            and b["fallback"] is False
            and b["reason"] == ("fixed" if i else "eligible")
            and b["plus"] is (q != 234)
            and b["inverse"] is False,
            "batch identity",
        )
        check(tuple(b[k] for k in DEMAND) == ((257, 0, 0, 0) if i else CASES[q][:4]), "batch demand")
        if i or policy == "observe":
            check(not any(b[k] for k in (*WORK, "peak_bytes", *CLOCKS)), "inactive work")
        else:
            factor = 2 if policy in {"paired", "meeting", "independent"} else 1
            check(
                b["edges"] <= b["events"] == b["seeks"] == factor * b["rounds"]
                and min(b[k] for k in ("events", "peak_bytes", *CLOCKS)) > 0
                and (b["counts"] > 0) == (policy == "heuristic"),
                "recorded work",
            )
        yield {k: v for k, v in b.items() if k not in CLOCKS}


def verify(records):
    check(len(records) == 14, "sweep count")
    invariant = {}
    images = []
    for p, expected in zip(records, ORDER, strict=True):
        policy, mode = expected.split("-")
        check(
            set(p) == {"policy", "mode", "status", "samples", "workers", "residency"}
            and (p["policy"], p["mode"], p["status"]) == (policy, mode, 0),
            "sweep order",
        )
        restart = mode == "http" and policy != "observe"
        workers(p, restart)
        images.append(residency(p["residency"]))
        check(len(p["samples"]) == 10, "sample count")
        for seat, (r, q) in enumerate(zip(p["samples"], CASES, strict=True)):
            work = list(sample(r, mode, policy, q, seat, restart))
            check(invariant.setdefault((q, policy), work) == work, "interface counters differ")
    check(len(invariant) == 70 and all(z == images[0] for z in images), "complete coverage")
    return records


def load(path=ROOT / "observations.jsonl"):
    check(not path.is_symlink(), "redirected capture")
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == PIN, "capture pin")
    return verify([json.loads(row) for row in raw.splitlines()])
