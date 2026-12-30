"""Historical accounting invariants. These are deliberately specific to the two plans."""

from collections import Counter
from receipts import ARMS, N, check

ATTEMPTS = {
    "ok",
    "timeout",
    "client_timeout",
    "memory_limit",
    "unsupported_bnode",
    "oversized_rows",
    "oversized_bytes",
    "transport_error",
}
CAPS = {"oversized_rows", "oversized_bytes"}
MEMORY = {
    "as_bytes",
    "as_peak_bytes",
    "hwm_bytes",
    "rss_bytes",
    "rchar_bytes",
    "io_read_bytes",
    "anon_bytes",
    "file_bytes",
}


def uint(n):
    return type(n) is int and 0 <= n < 1 << 64


def sample_memory(m, limit):
    check(set(m) == MEMORY and all(map(uint, m.values())), "memory fields")
    check(
        m["rss_bytes"] <= m["hwm_bytes"] and m["as_bytes"] <= m["as_peak_bytes"] <= limit,
        "memory bound",
    )


def refusal(r, http, limits):
    status = r["status"]
    lower, exact, size = r.get("minimum_rows"), r["reported_rows"], r.get("minimum_bytes")
    check((lower is not None) == (status == "oversized_rows" and exact is None), "row witness")
    check((size is not None) == (status == "oversized_bytes"), "byte witness")
    if status in CAPS:
        check("bytes" not in r and r["wire_status"] == status and not r["aborted"], "partial body")
        if status == "oversized_rows":
            if lower is not None:
                check(lower == limits["max_rows"] + 1, "row threshold")
            else:
                check(not http and uint(exact) and exact > limits["max_rows"], "exact ID rows")
        else:
            check(
                size == limits["max_bytes"] + 1
                and (http or uint(exact) and exact <= limits["max_rows"]),
                "byte threshold",
            )


def verify_sample(r, ref, slot, limits, caps, worker):
    status = r["status"]
    http = slot >= 2
    check(
        (r["case"], r["position"], r["sweep"]) == (ref["case"], int(ref["position"]), slot),
        "case order",
    )
    check(
        status in ATTEMPTS | {"unissued"}
        and r["issued"] is (status in ATTEMPTS)
        and r["delivery_unknown"] is False,
        "issuance",
    )
    if status == "ok":
        check(
            uint(r["rows"])
            and r["rows"] <= limits["max_rows"]
            and uint(r["answer"])
            and r["answer"] == 0
            and uint(r.get("blank_nodes", 0)),
            "typed response",
        )
        check(http or r["reported_rows"] == r["rows"], "ID count")
        if "shape" in ref:
            check((r["rows"], r.get("blank_nodes", 0)) == ref["shape"], "published shape")
        check(uint(r["bytes"]) and 0 < r["bytes"] <= limits["max_bytes"], "body length")
        grade = {"v3": ("match", "unverified"), "hdt": ("unverified", "match")}.get(
            ref["authority"]
        )
        check((r["primary"], r["secondary"]) == grade, "unsupported reference claim")
    else:
        check(
            r["rows"] is r["answer"] is None
            and "blank_nodes" not in r
            and r["primary"] == r["secondary"] == "incomplete",
            "failure as answer",
        )
    if not r["issued"]:
        check(
            r["reason"] == "monitor_error"
            and not r["aborted"]
            and not r["memory"]
            and all(
                r[k] is None
                for k in ("guard", "wire_status", "worker_exit", "native_ns", "reported_rows")
            )
            and not set(r)
            & {
                "start",
                "bytes",
                "call_ns",
                "wall_ns",
                "minimum_rows",
                "minimum_bytes",
                "http_status",
            },
            "invented suffix observation",
        )
        return
    check(r["start"] == worker and r["reason"] is None, "request worker")
    check(
        uint(r["wall_ns"]) and uint(r["call_ns"]) and 0 < r["wall_ns"] <= r["call_ns"],
        "outer clocks",
    )
    invalid = status == "unsupported_bnode" or (not caps and http and status == "oversized_rows")
    check(r["wire_status"] == ("ok" if invalid else status), "wire status")
    abort = status in {"client_timeout", "transport_error"} or (
        not caps and http and status == "oversized_bytes"
    )
    check(r["aborted"] is abort, "abort policy")
    check(
        (r["guard"], r["worker_exit"])
        == (("monitor_error", -6) if status == "transport_error" else (None, None)),
        "exit",
    )
    if abort:
        check(r["native_ns"] is None and not r["memory"], "invented post-abort observation")
    else:
        check(uint(r["native_ns"]) and r["native_ns"] <= r["wall_ns"], "API clock")
        sample_memory(r["memory"], limits["address_bytes"])
    if caps:
        code = 503 if http and status in CAPS | {"timeout", "memory_limit"} else None
        check(r.get("http_status") == code and (not http or r["reported_rows"] is None), "HTTP")
        refusal(r, http, limits)


def monitor(worker):
    m = worker["monitor"]
    count = m["ticks"]
    guarded = worker["reason"] == "transport_error"
    check(
        count >= 2
        and m["visible"] == m["free"] == count
        and not m["cuts"]
        and m["drain"] == m["scratch_high"] == m["space_low"] == 0
        and uint(m["vanished"]),
        "monitor census",
    )
    check(count == worker["observations"] + len(m["errors"]) + m["gone"], "lost monitor samples")
    check(m["kills"] == m["gone"] == len(m["errors"]) == int(guarded), "unexpected intervention")
    check(len(worker["allocation_failures"]) == int(guarded), "allocation diagnostic")
    if guarded:
        size = worker["allocation_failures"][0]
        check(
            uint(size)
            and size > 0
            and m["errors"] == [dict(stage="open", errno=13, tick=count - 1)],
            "terminal monitor evidence",
        )


def verify_arm(record, rows, refs, slot, design, caps):
    limits = design["limits"]
    for layout in ("v5", "seg"):
        sizes = design["images"][layout]["bytes"]
        for when in ("before", "after"):
            pages = record[when][layout]
            check(pages.keys() == sizes.keys(), "image files")
            for key, p in pages.items():
                check(
                    0 <= p["resident"] <= p["pages"] == (sizes[key] + 4095) // 4096
                    and (when == "after" or p["resident"] == 0),
                    "store page census",
                )
    workers = record["segments"]
    check(
        len(workers) == record["starts"] and record["written"] == N and record["torn"] == 0,
        "worker count",
    )
    totals = Counter()
    for i, w in enumerate(workers, 1):
        check(
            w["ready"]
            and w["closed"]
            and w["start"] == i
            and w["as_limit"] == limits["address_bytes"]
            and 0 < w["startup_ns"] < w["lifetime_ns"],
            "process receipt",
        )
        totals.update(w["child"])
        sample_memory(w["ready_memory"], w["as_limit"])
        if w["last_memory"]:
            sample_memory(w["last_memory"], w["as_limit"])
        check(w["scratch_peak"] == 0 and uint(w["observations"]), "scratch census")
        if caps:
            monitor(w)
    check(
        dict(totals, rss_peak=max(w["sweep_rss_peak"] for w in workers)) == record["child"],
        "child accounting",
    )
    check(record["elapsed_ns"] >= sum(r.get("call_ns", 0) for r in rows) > 0, "sweep clock")
    stopped = False
    worker = 1
    for r, ref in zip(rows, refs, strict=True):
        check(r["issued"] is (not stopped), "gap in attempted prefix")
        verify_sample(r, ref, slot, limits, caps, worker)
        if r["aborted"] or (r["issued"] and r["position"] == N):
            check(worker <= len(workers), "extra worker")
            w = workers[worker - 1]
            reason = r["status"] if r["aborted"] else "complete"
            check(
                (w["reason"], w["guard"], w["exit"])
                == (reason, r["guard"], -6 if r["guard"] else -15),
                "worker stop",
            )
            stopped = r["guard"] == "monitor_error"
            worker += 1
    check(
        worker == len(workers) + 1
        and record["outcome"] == ("monitor_error" if stopped else "complete"),
        "closure",
    )
    if caps:
        check(sum(r["issued"] for r in rows) == record["issued"], "attempt total")
        for k in ("status", "primary", "secondary"):
            check(Counter(r[k] for r in rows) == record[k], "sealed counts")


def validate(before, old, after, new, refs):
    a, b = before["design"], after["design"]
    check(
        {k: v for k, v in a.items() if k not in ("binaries", "kit")}
        == {
            k: v
            for k, v in b.items()
            if k not in ("binaries", "kit", "recycle_every", "seed", "delivery", "monitor")
        },
        "shared controls",
    )
    check(
        b["delivery"] == "bounded-v1"
        and b["recycle_every"] == 0
        and b["seed"] is None
        and b["cool"]
        and not b["owned"]
        and b["pages"] == "off",
        "treatment",
    )
    check(
        [j["key"] for j in b["jobs"]] == [f"{i:02}-{arm}-off" for i, arm in enumerate(ARMS)],
        "schedule",
    )
    for meta, runs, caps in [(before, old, False), (after, new, True)]:
        for slot, (rec, rows) in enumerate(zip(meta["sweeps"], runs, strict=True)):
            verify_arm(rec, rows, refs, slot, meta["design"], caps)
    for pool in zip(*old, *new, strict=True):
        if any(r["status"] == "ok" for r in pool):
            check(not any(r["status"] in CAPS for r in pool[4:]), "refusal on a delivered case")
        check(
            len(
                {
                    (r["rows"], r["answer"], r.get("blank_nodes", 0), r["primary"], r["secondary"])
                    for r in pool
                    if r["status"] == "ok"
                }
            )
            <= 1,
            "answer conflict",
        )
