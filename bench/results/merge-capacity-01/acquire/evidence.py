"""Independent receipt parser. All command, response, marker and time checks run again offline."""

from base64 import b64decode
import math
from pathlib import Path

import pins
import protocol as p


def folder(root, job):
    return root / "workers" / f'{job["slot"]:03d}'


def start(reg, job, receipt, log):
    launch = receipt["launch"]
    base = reg["base"]
    binary = pins.program(reg, job)["path"]
    scratch = str(folder(Path(reg["root"]), job) / "scratch")
    expected = p.expected_launch(job, binary, base, scratch, launch["port"])
    p.check(p.wire(launch) == p.wire(expected), "command or environment drift")
    expected_n = p.LIMITS["expected_triples"]
    ready = b64decode(receipt["ready"], validate=True)
    p.check(ready == f"ready {expected_n} sipcross454-v1\n".encode() and not log, "bad startup")


def measured(turn, body):
    vals = turn["result"]
    keys = {"status", "wall_ns", "ids_ns", "id_rows", "start"}
    p.check(vals["status"] == "ok", "worker "+str(vals["status"]))
    p.check(vals.keys() == keys and vals["start"] == 1 and
            all(type(vals[k]) is int for k in keys-{"status"}), "unexpected driver fields")
    p.check(0 < vals["ids_ns"] <= vals["wall_ns"] <= (p.LIMITS["timeout"]+p.LIMITS["grace"])*10**9,
            "outside wall or API time bounds")
    result = p.grade(turn["case"], body)
    p.check(result["rows"] == vals["id_rows"], "incorrect pipe cardinality")
    return dict(ns=vals["ids_ns"], wall_ns=vals["wall_ns"], **result)


def inspect(reg, job, receipt, log):
    """Retain valid and invalid calls. A failed worker never contributes timing credit."""
    errors, details = [], []
    if receipt.get("exception"):
        errors.append(receipt["exception"])
    if type(receipt.get("exit")) is not int or receipt["exit"] != 0:
        errors.append("unexpected worker exit")
    mark = receipt["ready_end"]
    try:
        p.check(all(type(receipt[k]) is int and receipt[k] >= 0 for k in
                    ("slot", "start", "ready_ns", "end", "rss", "user_us", "kernel_us", "ready_end"))
                and receipt["slot"] == job["slot"] and receipt["start"] <= receipt["ready_ns"] <
                receipt["end"] and receipt["rss"] > 0, "incomplete process accounting")
        p.check(0 < receipt["ready_ns"]-receipt["start"] <= p.LIMITS["startup_timeout"]*10**9,
                "startup time bound")
        for field in ("load_before", "load_after"):
            load = receipt[field]
            p.check(isinstance(load, (list, tuple)) and len(load) == 3
                    and all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in load),
                    "invalid load reading")
        p.check(0 <= mark <= len(log), "bad startup boundary")
        start(reg, job, receipt, log[:mark])
    except (KeyError, TypeError, ValueError) as ex:
        errors.append("startup "+str(ex))
    if len(receipt["calls"]) != len(job["turns"]):
        errors.append("incomplete dispatch")
    last = receipt.get("ready_ns", 0)
    for i, item in enumerate(job["turns"]):
        result = dict(**item, turn=i, status="unissued")
        if i < len(receipt["calls"]):
            turn = receipt["calls"][i]
            faults = []
            try:
                p.check(all(turn[k] == item[k] for k in item)
                        and turn["sent"] == p.sha(p.frame(item)),
                        "wrong request")
                p.check(all(type(turn[k]) is int for k in ("begin", "end", "stderr_end"))
                        and last <= turn["begin"] < turn["end"] <= receipt["end"], "overlap or boundary")
                p.check(0 < turn["result"]["wall_ns"] <= turn["end"]-turn["begin"], "caller boundary")
                body = b64decode(turn["body"], validate=True)
                result.update(measured(turn, body))
            except (KeyError, ValueError, TypeError, RecursionError) as ex:
                faults.append("response "+str(ex))
            end = turn.get("stderr_end", mark)
            try:
                p.check(mark <= end <= len(log), "stderr interval")
                result["route"] = p.observe(job, item, log[mark:end])
            except (KeyError, ValueError, TypeError) as ex:
                faults.append("diagnostic "+str(ex))
            mark, last = end, turn.get("end", last)
            result["status"] = "ok" if not faults else " | ".join(faults)
            errors.extend(f"{i} {msg}" for msg in faults)
        details.append(result)
    if mark != len(log):
        errors.append("unassigned stderr")
    return dict(errors=errors, details=details)


def coherence(roster, heldout=False):
    """Known route drift stops the study. Feature3 drift is separately reported."""
    expected, drift = {}, []
    for job, report in roster:
        for row in report["details"]:
            if not job["trace"] or row["status"] != "ok":
                continue
            trace = row["route"]
            key = row["case"]
            if (key == "feature3") != heldout:
                continue
            value = (trace["merges"], trace["pso"], trace["completed"])
            if expected.setdefault(key, value) != value:
                drift.append(dict(slot=job["slot"], case=key, turn=row["turn"],
                                  expected=expected[key], actual=value))
    return drift
