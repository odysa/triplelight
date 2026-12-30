"""Small in-memory mutations of the observed records. No graph or side effects."""

from audit import verify_arm
from receipts import check
from tables import dist


def regressions(meta, runs, refs):
    count = 0

    def reject(i, item, key, value):
        nonlocal count
        absent = object()
        previous = item.get(key, absent)
        item[key] = value
        try:
            verify_arm(meta["sweeps"][i], runs[i], refs, i, meta["design"], True)
        except ValueError:
            count += 1
        else:
            raise RuntimeError(f"accepted a changed {key}")
        finally:
            if previous is absent:
                del item[key]
            else:
                item[key] = previous

    # Smallest halted sweep. Include both timeout and fatal stops.
    rows = runs[2]
    record = meta["sweeps"][2]
    worker = record["segments"][-1]
    last = record["issued"] - 1
    ok = next(r for r in rows if r["status"] == "ok")
    timeout = next(r for r in rows if r["status"] == "client_timeout")
    lower = next(r for r in rows if r["status"] == "oversized_rows")
    reject(2, ok, "primary", "unverified")
    reject(2, ok, "answer", 1)
    reject(2, ok, "rows", 100001)
    reject(2, ok, "position", 0)
    reject(2, ok, "native_ns", ok["wall_ns"] + 1)
    reject(2, ok["memory"], "as_peak_bytes", worker["as_limit"] + 1)
    reject(2, lower, "minimum_rows", 100000)
    reject(2, lower, "http_status", 200)
    reject(2, lower, "answer", 0)
    reject(2, timeout, "native_ns", 0)
    reject(2, timeout, "aborted", False)
    reject(2, rows[last], "worker_exit", 0)
    reject(2, rows[last], "guard", None)
    reject(2, rows[last + 1], "issued", True)
    reject(2, rows[last + 1], "wall_ns", 0)
    reject(2, worker, "allocation_failures", [])
    reject(2, worker, "as_limit", 1)
    reject(2, worker["monitor"]["errors"][0], "errno", 0)
    reject(2, worker["monitor"], "ticks", 2)
    reject(2, record, "outcome", "complete")
    reject(2, record["child"], "rss_peak", 0)
    reject(2, record["before"]["seg"]["graph.seg"], "resident", 1)
    reject(2, record["status"], "ok", 0)
    reject(2, record, "elapsed_ns", 1)
    reject(3, next(r for r in runs[3] if r["status"] == "oversized_bytes"), "minimum_bytes", 1)
    reject(
        0,
        next(
            r for r in runs[0] if r["status"] == "oversized_rows" and r["reported_rows"] is not None
        ),
        "reported_rows",
        100000,
    )
    reject(0, runs[0][91], "rows", 8)
    check(
        dist([]) == [0, None, None, None, None] and dist([-10, 0, 1, 2]) == [4, -7, 0, 2, 2],
        "quantiles",
    )
    return count
