"""Additional invariants for the ordinary #721 worker, with HTTP draining disabled."""

from collections import Counter

from origin import require

ENVELOPE = len(b'{"head":{"vars":[]},"results":{"bindings":[]}}')
HTTP_CODES = {"timeout": 503, "memory_limit": 503, "syntax": 400, "storage_error": 500, "unsupported": 501}


def frame(row):
    # run.check_body accepts only binding objects. On row overflow it checks
    # the list length earlier, so the payload could instead contain numbers.
    status = row["status"]
    if status in ("ok", "oversized_rows") and "bytes" in row:
        n, width = (row["typed"][0], 3) if status == "ok" else (row["observed_rows"], 2)
        require(row["bytes"] >= ENVELOPE + max(0, width * n - 1), "impossible response length")
    if status == "worker_oom":
        # OOM can supersede a completed response or an exception before reply.
        return
    mode = row["mode"]
    native = mode + "_ns" in row
    if status in {"client_timeout", "transport_error"}:
        require(not native, "exception cannot retain native clock")
    elif mode == "ids":
        require(native, "missing helper clock")
    elif status in HTTP_CODES:
        require(row.get("http_status") == HTTP_CODES[status], "HTTP status and reason disagree")
    elif status == "error":
        require("http_status" in row and row["http_status"] not in (400, 500, 501), "unmapped HTTP error")
    elif status == "oversized_bytes" or (status == "invalid_answer" and "bytes" not in row):
        require(not native, "abandoned HTTP read clock")
    else:
        require(
            status in {"ok", "invalid_answer", "oversized_rows", "unsupported_bnode"}, "impossible HTTP reason"
        )


def validate_attempts(pack):
    """Only the non-resetting memory.events counters bracket sequential requests."""
    totals = Counter()
    complete = "cgroups" not in pack["summary"]["issues"]
    previous = None
    for row in pack["samples"]:
        frame(row)
        if not complete:
            continue
        leaf = pack["workers"][row["start"] - 1]
        if previous != row["start"]:
            previous = row["start"]
            totals.clear()
        # poll() may have seen a live process before reap. A reported status
        # from a process which already exited cannot change on reap.
        if row.get("worker_exit") is not None:
            require(row["worker_exit"] == leaf["worker_exit"], "conflicting worker return codes")
        for field in ("oom", "oom_kill", "max_events"):
            delta = row["cgroup"][field + "_delta"]
            if delta is not None:
                totals[field] += delta
            require(
                leaf["ready"][field] + totals[field] <= leaf["final"][field],
                "counter exceeds observed worker lifetime",
            )
