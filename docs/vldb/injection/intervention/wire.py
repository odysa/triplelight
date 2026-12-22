"""Strict wire format for one clean JVM per arm."""
import re

from ...cardinality import java, volume_io
from audit_pack import require

MODES = ("BASE", "REPLAY", "LIVE_BASE", "LIVE_HINT")
RECORD = {"recorded_timeout": "timeout", "recorded_window": "window"}


def checksum(value):
    require(re.fullmatch("[a-f0-9]{64}", value), "invalid image")
    return value


def command(call, ranks):
    hints = call.get("hints", ())
    values = ",".join(str(n if n is not None else -1) for n in hints) if hints else "-"
    return f'{call["phase"]} {ranks[call["key"]]} {call.get("stop", 0)} {values} {call.get("state", "-")}\n'


def packet(mode, queries, keys, calls):
    require(mode in MODES and queries.count(b"\n") == len(keys), "question framing")
    require(queries.endswith(b"\n") and b"\r" not in queries, "roster terminator")
    ranks = dict(zip(keys, range(len(keys)), strict=True))
    require(len(ranks) == len(keys), "duplicate query")
    commands = "".join(command(c, ranks) for c in calls)
    return f"{mode} {len(keys)} {len(calls)}\n".encode() + queries + commands.encode("ascii")


def header(line, mode, graph):
    tag, *parts = line.split()
    sizes = tuple(java.numeric(p) for p in parts[:5])
    values = tuple(graph[k] for k in ("triples", "subjects", "predicates", "objects", "shared"))
    require(tag == "H" and sizes == values and len(parts) == 11 and parts[5] == mode,
            "profile or graph mismatch")
    parse, mapped, setup, inspect = map(java.numeric, parts[6:10])
    return dict(parse_ns=parse, map_ns=mapped, setup_ns=setup, initial_inspect_ns=inspect,
                empty=checksum(parts[-1]))


def attempt(line, mode, index, instruction, roster, syntax):
    tag, ordinal, phase, rank, status, count, *tail = line.split()
    require(tag == "V" and ordinal == str(index) and phase == instruction["phase"], "attempt order")
    n = java.numeric(rank)
    key = instruction["key"]
    require(n < len(roster) and roster[n] == key, "query rank")
    if mode == "REPLAY":
        stop = instruction.get("stop", 0)
        marker = "recorded_timeout" if stop > 0 else "recorded_window" if stop < 0 else None
        require(status not in RECORD.values() and (status if status in RECORD else None) == marker,
                "failed to reproduce stop event")
    else:
        require(status not in RECORD, "forced outcome outside of replay")
    normalized = RECORD.get(status, status)
    shape = syntax[key][0]
    require(normalized in volume_io.STATUS and (normalized == "window" or
            (normalized == shape if shape != "ready" else normalized not in volume_io.DECLINED)),
            "recorded status incompatible with syntax")
    require((count != "-") == (status == "count"), "partial answer")
    number = java.numeric(count) if status == "count" else None
    require(number is None or number < 1 << 63, "overflow")
    metrics = volume_io.performance(tail[:8], normalized)
    checks, elapsed, inspection = map(java.numeric, tail[8:-1])
    require(normalized not in {"count", "timeout"} or checks > 0, "missing completion check")
    require(normalized not in volume_io.DECLINED | {"window"} or checks == 0, "unexpected checks")
    require(status != "recorded_timeout" or checks == instruction["stop"], "wrong replay ordinal")
    require(mode != "REPLAY" or tail[-1] == instruction["state"], "cache image mismatch")
    return dict(key=key, phase=phase, status=status, rows=number, metrics=metrics, checks=checks,
                work_ns=elapsed, inspect_ns=inspection, state=checksum(tail[-1]))


def decode(raw, mode, graph, registration, calls):
    require(mode in MODES and raw.endswith(b"\n"), "bad endpoint")
    lines = raw.decode("ascii").splitlines()
    require(len(lines) == 2 + len(calls), "missing attempts")
    stats = header(lines[0], mode, graph)
    rows = [attempt(line, mode, i, call, registration["roster"], registration["syntax"])
            for i, (call, line) in enumerate(zip(calls, lines[1:-1], strict=True))]
    tag, *fields = lines[-1].split()
    count, work, inspect, loop = map(java.numeric, fields)
    require(tag == "E" and count == len(rows) and work == sum(r["work_ns"] for r in rows)
            and inspect == stats["initial_inspect_ns"] + sum(r["inspect_ns"] for r in rows)
            and loop >= work + inspect - stats["initial_inspect_ns"], "inconsistent timing ledger")
    return stats | dict(evaluation_ns=work, inspect_ns=inspect, loop_ns=loop), rows
