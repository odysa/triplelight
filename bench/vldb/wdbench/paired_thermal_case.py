"""Reconstruct one fresh-process series and its observed page and worker boundaries."""

from . import gap_attempts, gap_cache
from audit_pack import require, same, uint
from cgroup_v2 import COUNTERS
from owned_audit import exit_code
from paired_thermal import START_FAILURES

IDENTITY = {"mode", "case", "start"}
SLOT = IDENTITY | {"repeat", "window"}


def residency(config, series, previous, inventory):
    before, after = series["before"], series["after"]
    series_start, ready, stopped = (series[k] for k in ("begin_ns", "startup_end_ns", "stopped_ns"))
    left, first, total = gap_cache.inventory(before, config["manifest_sha256"])
    right, last, _ = gap_cache.inventory(after, config["manifest_sha256"])
    require(
        before["boot"] == after["boot"] == config["boot_sha256"]
        and before["advise_requested"] and not after["advise_requested"]
        and left == right and before["page_size"] == after["page_size"],
        "incompatible page observations",
    )
    require(
        all(uint(n, 1) for n in (series_start, ready, stopped))
        and previous < before["start_ns"] <= before["end_ns"] <= series_start < ready <= stopped <= after["start_ns"],
        "worker or page clocks",
    )
    current = (left, before["page_size"])
    require(inventory is None or current == inventory, "inventory drift")
    return current, dict(
        observed_cold=first == 0, before_pages=first, after_pages=last, total_pages=total,
        startup_ns=ready - series_start, startup_verified=series["ready"],
    )


def lifetime(config, series, leaf, rows, blocked):
    require(
        leaf.keys() == {"mode", "start", "worker_exit", "reason", "controls", "ready", "final"}
        and leaf["mode"] == series["mode"] and uint(leaf["start"], 1) and leaf["start"] == series["start"]
        and leaf["reason"] == series["reason"] and exit_code(leaf["worker_exit"])
        and same(leaf["controls"], config["cgroup_v2"]),
        "worker identity",
    )
    ready, final, reason = leaf["ready"], leaf["final"], leaf["reason"]
    require(series["ready"] is (ready is not None), "startup state")
    if ready is None and leaf["worker_exit"] is None and final.get("peak_bytes") == 0:
        # exec can fail before there is any process in a newly created leaf.
        require(
            reason == "startup_failure" and final.keys() == gap_attempts.GAUGES | set(COUNTERS)
            and all((uint(v) and v == 0) or (k in {"read_bytes", "pgmajfault"} and v is None)
                    for k, v in final.items()),
            "empty leaf",
        )
    else:
        gap_attempts.snapshot(final, False)
    require(
        (reason in {"startup_oom", "worker_oom"}) == bool(final["oom_kill"]),
        "unattributed OOM",
    )
    if ready is None:
        require(not rows and reason in START_FAILURES, "attempt after startup failure")
        return
    gap_attempts.snapshot(ready, False)
    require(leaf["worker_exit"] is not None, "missing worker exit")
    peak = ready["peak_bytes"]
    for row in rows:
        metrics = row["cgroup"]
        require(metrics["peak_bytes"] >= peak, "decreasing worker peak")
        require(not metrics["oom_kill_delta"] or row["status"] == "worker_oom", "unattributed request OOM")
        peak = metrics["peak_bytes"]
    require(final["peak_bytes"] >= peak, "decreasing final peak")
    for name in ("max_events", "oom", "oom_kill"):
        added = sum(row["cgroup"][name + "_delta"] or 0 for row in rows)
        require(ready[name] + added <= final[name], "contradictory cgroup counter")
    if rows and rows[-1].get("aborted"):
        require(reason == rows[-1]["status"], "aborted worker cause")
    elif blocked:
        require(reason in ("exited_between_requests", "worker_oom"), "unexplained missing repeat")
    else:
        require(reason in ("complete", "worker_oom"), "unexplained worker termination")


def answer(row):
    if row["status"] == "ok":
        return (*row["typed"], row.get("blank_nodes", 0))
    return None


def agreement(left, right):
    a, b = answer(left), answer(right)
    if a is None or b is None:
        return "incomplete"
    return "agree" if a == b else "mismatch"


def attempts(config, key, series, entries, bag, expected_blanks):
    """Recompute all temperature labels independently of the emitting worker."""
    rows, details = [], []
    for i, entry in enumerate(entries):
        require(same({k: entry[k] for k in IDENTITY}, key) and uint(entry["repeat"]) and entry["repeat"] == i,
                "reordered repeat")
        if "sample" not in entry:
            require(entry.keys() == SLOT | {"cause"} and entry["window"] == "blocked"
                    and entry["cause"] == series["reason"], "blocked repeat")
            details.append(dict(window="blocked", status="blocked", cause=entry["cause"]))
            continue
        require(
            entry.keys() == SLOT | {"sample"} and len(rows) == i
            and series["ready"] is True and not (rows and rows[-1].get("aborted")),
            "restart or attempt after a blocked slot",
        )
        row = entry["sample"]
        require(same({k: row[k] for k in IDENTITY}, key) and "cross_mode" not in row, "wrong worker or case")
        gap_attempts.check_sample(row, config, bag)
        if row["reference"] == "match":
            require(row.get("blank_nodes", 0) == expected_blanks, "unexpected blank count")
        label = "initial" if not i else "warm" if all(r["status"] == "ok" for r in rows) else "repeat_after_failure"
        require(entry["window"] == label, "wrong warm classification")
        details.append(dict(
            window=label, status=row["status"], reference=row["reference"], wall_ns=row["wall_ns"],
            mode_ns=row.get(key["mode"] + "_ns"), rows=row.get("typed", [None])[0],
            same_as_initial=agreement(row, rows[0]) if rows else None,
        ))
        rows.append(row)
    require(
        sum(r["wall_ns"] for r in rows) <= series["stopped_ns"] - series["startup_end_ns"],
        "request clocks exceed worker lifetime",
    )
    return rows, details


def check(config, key, series, entries, leaf, previous, inventory, bag, expected_blanks):
    require(
        series.keys() == IDENTITY | {"before", "after", "begin_ns", "startup_end_ns", "stopped_ns", "ready", "reason"}
        and same({k: series[k] for k in IDENTITY}, key),
        "wrong launch",
    )
    inventory, observed = residency(config, series, previous, inventory)
    rows, details = attempts(config, key, series, entries, bag, expected_blanks)
    lifetime(config, series, leaf, rows, len(entries) - len(rows))
    report = dict(
        key, **observed, worker_outcome=leaf["reason"], peak_bytes=leaf["final"]["peak_bytes"],
        startup_plus_first_wall_ns=observed["startup_ns"] + rows[0]["wall_ns"] if rows else None,
        attempts=details,
    )
    return inventory, report
