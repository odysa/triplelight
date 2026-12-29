"""Independent receipt parser. All command, response, marker and time checks run again offline."""

from base64 import b64decode
from pathlib import Path
import re
import signal

import pins
import protocol as p


def folder(root, job):
    return root / "workers" / f'{job["slot"]:03d}'


def start(reg, job, receipt, log):
    mode = job["mode"]
    launch = receipt["launch"]
    base = reg["base"]
    binary = pins.program(reg, job)["path"]
    scratch = str(folder(Path(reg["root"]), job) / "scratch")
    expected = p.expected_launch(job, binary, base, scratch, launch["port"])
    p.check(launch == expected, "command or environment drift")
    expected_n = p.LIMITS["expected_triples"]
    ready = b64decode(receipt["ready"], validate=True)
    if mode != "http":
        p.check(ready == f"ready {expected_n}\n".encode() and not log, "bad embedded startup")
        return None
    target = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer",
                  value=str(expected_n))
    p.check(p.decode(ready) == {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": target}]}},
            "bad HTTP startup count")
    header = (rb"opened disk snapshot " + re.escape(base.encode()) + rb" in [0-9]+\.[0-9]{2}s\n"
              rb"optimizer statistics: off\nserving SPARQL at http://127\.0\.0\.1:" +
              str(launch["port"]).encode() + rb"/sparql\n")
    lines = re.match(header, log)
    p.check(lines, "missing or unexpected HTTP startup output")
    return p.observe(job, "count", log[lines.end():])


def measured(mode, turn, body):
    vals = turn["result"]
    ns = mode+"_ns"
    keys = {"status", "wall_ns", ns, "start"}
    row_key = "id_rows" if mode == "ids" else "owned_rows"
    if mode != "http":
        keys.add(row_key)
    p.check(vals["status"] == "ok", "worker "+str(vals["status"]))
    p.check(vals.keys() == keys and vals["start"] == 1 and
            all(type(vals[k]) is int for k in keys-{"status"}), "unexpected driver fields")
    p.check(0 < vals[ns] <= vals["wall_ns"] <= (p.LIMITS["timeout"]+p.LIMITS["grace"])*10**9,
            "outside wall or API time bounds")
    result = p.grade(turn["case"], body)
    if mode != "http":
        p.check(result["rows"] == vals[row_key], "incorrect pipe cardinality")
    return dict(ns=vals[ns], wall_ns=vals["wall_ns"], **result)


def inspect(reg, job, receipt, log):
    """Retain valid and invalid calls. A failed worker never contributes timing credit."""
    errors, details = [], []
    if receipt.get("exception"):
        errors.append(receipt["exception"])
    if receipt.get("exit") != (-int(signal.SIGTERM) if job["mode"] == "http" else 0):
        errors.append("unexpected worker exit")
    mark = receipt["ready_end"]
    startup = None
    try:
        p.check(receipt["slot"] == job["slot"] and receipt["start"] <= receipt["ready_ns"] <
                receipt["end"] and receipt["rss"] > 0, "incomplete process accounting")
        p.check(0 <= mark <= len(log), "bad startup boundary")
        startup = start(reg, job, receipt, log[:mark])
    except (KeyError, TypeError, ValueError) as ex:
        errors.append("startup "+str(ex))
    if len(receipt["calls"]) != len(job["cases"]):
        errors.append("incomplete dispatch")
    last = receipt.get("ready_ns", 0)
    for i, name in enumerate(job["cases"]):
        result = dict(case=name, turn=i//3, pos=i%3, status="unissued")
        if i < len(receipt["calls"]):
            turn = receipt["calls"][i]
            faults = []
            try:
                p.check(turn["case"] == name and turn["sent"] == reg["queries"][name]["sent"],
                        "wrong request")
                p.check(last <= turn["begin"] < turn["end"] <= receipt["end"], "overlap or boundary")
                p.check(0 < turn["result"]["wall_ns"] <= turn["end"]-turn["begin"], "caller boundary")
                body = b64decode(turn["body"], validate=True)
                result.update(measured(job["mode"], turn, body))
            except (KeyError, ValueError, TypeError, RecursionError) as ex:
                faults.append("response "+str(ex))
            end = turn["stderr_end"]
            try:
                p.check(mark <= end <= len(log), "stderr interval")
                result["route"] = p.observe(job, name, log[mark:end])
            except (KeyError, ValueError, TypeError) as ex:
                faults.append("diagnostic "+str(ex))
            mark, last = end, turn["end"]
            result["status"] = "ok" if not faults else " | ".join(faults)
            errors.extend(f"{i} {msg}" for msg in faults)
        details.append(result)
    if mark != len(log):
        errors.append("unassigned stderr")
    return dict(errors=errors, startup=startup, details=details)


def coherence(roster):
    """Compare diagnostics without assuming one merge call per morsel."""
    expected, drift = {}, []
    for job, report in roster:
        for row in report["details"]:
            if not job["trace"] or row["status"] != "ok":
                continue
            trace = row["route"]
            key = row["case"]
            value = (trace["merges"], trace["pso"], trace["completed"])
            if expected.setdefault(key, value) != value:
                drift.append(dict(slot=job["slot"], case=key, turn=row["turn"],
                                  expected=expected[key], actual=value))
    return drift
