"""Parse all enrolled response bytes. Never require a live worker during replay."""

from base64 import b64decode, b64encode
from pathlib import Path
import re
import signal

import pins
import protocol as p


def folder(root, job):
    return root / "workers" / f'{job["slot"]:04d}'


def unpack(data, cap):
    raw = b64decode(data, validate=True)
    p.check(len(raw) <= cap and b64encode(raw).decode() == data, "invalid or oversized encoding")
    return raw


def startup(reg, job, receipt, log):
    launch = receipt["launch"]
    scratch = str(folder(Path(reg["root"]), job) / "scratch")
    program = pins.program(reg, job)
    expected = p.expected_launch(reg, job, program["path"], scratch, launch["port"])
    p.check(p.wire(launch) == p.wire(expected) and receipt["starts"] == 1, "launch drift")
    p.check(receipt["exe"] == program["sha"], "wrong executable")
    n = p.LIMITS["expected_triples"]
    ready = unpack(receipt["ready"], 4096)
    if job["mode"] != "http":
        p.check(ready == f"ready {n}\n".encode() and not log, "bad embedded startup")
        return
    target = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=str(n))
    p.check(p.decode(ready) == {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": target}]}},
            "HTTP startup count")
    header = (rb"opened disk snapshot " + re.escape(reg["base"].encode()) + rb" in [0-9]+\.[0-9]{2}s\n"
              rb"optimizer statistics: off\nserving SPARQL at http://127\.0\.0\.1:" +
              str(launch["port"]).encode() + rb"/sparql\n")
    p.check(re.fullmatch(header, log), "unexpected HTTP startup output")


def measured(job, turn, body):
    api = job["mode"]
    result = turn["result"]
    p.check(result["status"] == "ok", "worker "+str(result["status"]))
    keys = {"status", "wall_ns", api+"_ns", "start"}
    if api != "http":
        row_key = "id_rows" if api == "ids" else "owned_rows"
        keys.add(row_key)
    p.check(result.keys() == keys and result["start"] == 1 and
            all(type(result[k]) is int for k in keys-{"status"}), "driver fields")
    limit_ns = (p.LIMITS["timeout"]+p.LIMITS["grace"])*10**9
    p.check(0 < result[api+"_ns"] <= result["wall_ns"] <= limit_ns, "clock bounds")
    answer = p.grade(job["case"], body)
    if api != "http":
        p.check(result[row_key] == answer["rows"], "wrong native cardinality")
    ref = p.reference(job["case"])
    p.check(answer == {k: ref[k] for k in answer}, "answer commitments")
    return answer


def inspect(reg, job, receipt, log):
    errors, details = [], []
    if receipt.get("exception"):
        errors.append(receipt["exception"])
    if receipt.get("exit") != (-int(signal.SIGTERM) if job["mode"] == "http" else 0):
        errors.append("unexpected worker exit")
    if receipt.get("scratch_empty") is not True:
        errors.append("retained scratch")
    if receipt["ready_end"] != len(log):
        errors.append("unexpected stderr after startup")
    try:
        fields = ("start", "ready_ns", "end", "slot", "ready_end", "rss", "user_us", "kernel_us")
        p.check(all(type(receipt[k]) is int and receipt[k] >= 0 for k in fields)
                and receipt["slot"] == job["slot"] and receipt["start"] < receipt["ready_ns"]
                < receipt["end"] and receipt["rss"] > 0, "process accounting")
        p.check(receipt["ready_ns"] - receipt["start"] <= (p.LIMITS["startup_timeout"]+1)*10**9,
                "startup time")
        startup(reg, job, receipt, log)
    except (ValueError, TypeError, KeyError, RecursionError) as ex:
        errors.append("startup "+str(ex))

    if len(receipt["calls"]) != 2:
        errors.append("incomplete dispatch")
    last = receipt["ready_ns"]
    for i, label in enumerate(("first", "repeat")):
        row = dict(turn=label, status="unissued")
        if i < len(receipt["calls"]):
            turn = receipt["calls"][i]
            result = turn["result"]
            row.update(status=result.get("status", "missing"), wall_ns=result.get("wall_ns"),
                       ns=result.get(job["mode"]+"_ns"))
            try:
                body = unpack(turn["body"], p.LIMITS["max_bytes"])
                row.update(body=p.sha(body), size=len(body))
                p.check(turn["sent"] == reg["queries"][job["case"]]["sent"] and turn["case"] == job["case"],
                        "wrong request")
                p.check(all(type(turn[k]) is int for k in ("begin", "end", "stderr_end"))
                        and last <= turn["begin"] < turn["end"] <= receipt["end"], "overlap or boundary")
                p.check(0 < result["wall_ns"] <= turn["end"]-turn["begin"], "caller boundary")
                p.check(turn["stderr_end"] == len(log), "stderr boundary")
                row.update(measured(job, turn, body))
            except (KeyError, TypeError, ValueError, RecursionError) as ex:
                row["error"] = str(ex)
                errors.append(label+" "+str(ex))
            last = turn["end"]
        details.append(row)
    return dict(errors=errors, details=details)
