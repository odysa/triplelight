"""Validate one private runtime-probe log after its worker has exited."""
import json

FIELDS = (
    "v", "request", "limit_bytes", "admitted_bytes", "reserved_bytes", "peak_reserved_bytes",
    "unwound_bytes", "refusals", "refused_bytes", "materialized_rows", "materialized_bytes",
    "flat_rows", "flat_bytes", "spill_bytes", "live_spill_bytes", "peak_spill_bytes",
    "aborted_spill_bytes", "cleanup_failures",
)


def validate(row, request, memory_mib, force=None):
    if (set(row) != {*FIELDS, "force_rows", "saturated"}
            or any(type(row[k]) is not int or not 0 <= row[k] < (1 << 64) for k in FIELDS)
            or row["v"] != 1 or row["request"] != request or row["limit_bytes"] != memory_mib << 20
            or row["saturated"] is not False or row["force_rows"] != force
            or type(row["force_rows"]) is not type(force)):
        raise ValueError("invalid or saturated resource report")
    if (row["reserved_bytes"] or row["live_spill_bytes"] or row["cleanup_failures"]
            or row["peak_reserved_bytes"] > min(row["limit_bytes"], row["admitted_bytes"])
            or row["unwound_bytes"] > row["admitted_bytes"]
            or bool(row["refusals"]) != bool(row["refused_bytes"])
            or max(row["peak_spill_bytes"], row["aborted_spill_bytes"]) > row["spill_bytes"]
            or row["materialized_bytes"] < 24 * row["materialized_rows"]
            or row["flat_bytes"] < 8 * row["flat_rows"] or row["flat_bytes"] % 8):
        raise ValueError("inconsistent reservations, materialization or cleanup")


def records(path, count, memory_mib, force=None):
    rows = list(map(json.loads, path.read_bytes().splitlines()))
    if len(rows) != count:
        raise ValueError("missing or unexpected worker reports")
    for i, row in enumerate(rows, 1):
        validate(row, i, memory_mib, force)
    return rows


def finish(worker):
    """Drain an untimed pipe worker before the session's normal termination.

    A flushed status or a large body can arrive before the budget record.
    EOF lets the worker finish that record. Aborted requests still fail
    verification and remain in the caller's private attempt file.
    """
    proc = worker.proc
    if proc is None:
        raise ValueError("diagnostic worker stopped early")
    proc.stdin.close()
    if proc.wait(timeout=10):
        raise ValueError("diagnostic worker failed at shutdown")
