"""Parse all enrolled response bytes. Never require a live worker during replay."""

from base64 import b64decode, b64encode
from pathlib import Path
import re
import signal

import protocol as p


def folder(root, job):
    return root / "workers" / f'{job["slot"]:04d}'


def unpack(data, cap):
    raw = b64decode(data, validate=True)
    p.need(len(raw) <= cap and b64encode(raw).decode() == data, "invalid or oversized encoding")
    return raw


def startup(reg, job, receipt, log):
    launch = receipt["launch"]
    scratch = str(folder(Path(reg["root"]), job) / "scratch")
    program = p.executable(reg, job)
    expected = p.expected_launch(reg, job, scratch, launch["port"])
    p.need(p.wire(launch) == p.wire(expected) and receipt["starts"] == 1, "launch drift")
    p.need(receipt["exe"] == program["sha"], "wrong executable")
    n = reg["limits"]["expected_triples"]
    ready = unpack(receipt["ready"], 4096)
    if job["mode"] != "http":
        p.need(ready == f"ready {n}\n".encode() and not log, "bad embedded startup")
        return
    target = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=str(n))
    p.need(p.parse(ready) == {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": target}]}},
            "HTTP startup count")
    header = (rb"opened disk snapshot " + re.escape(reg["store"].encode()) + rb" in [0-9]+\.[0-9]{2}s\n"
              rb"optimizer statistics: off\nserving SPARQL at http://127\.0\.0\.1:" +
              str(launch["port"]).encode() + rb"/sparql\n")
    if job["block"] < 0:
        log = b"".join(line for line in log.splitlines(keepends=True) if not line.startswith(b"plan_trace "))
    p.need(re.fullmatch(header, log), "unexpected HTTP startup output")


def calls(reg, job):
    return 1 if job["block"] < 0 else reg["calls"]


def inspect(reg, job, rec, raw, check):
    errors, details = [], []
    sample = None
    case, mode = reg["cases"][job["case"]], job["mode"]
    if rec.get("exception"):
        errors.append(rec["exception"])
    if rec.get("exit") != (-int(signal.SIGTERM) if mode == "http" else 0):
        errors.append("unexpected exit")
    if not rec.get("scratch_empty") or rec.get("sampling_error"):
        errors.append("scratch or sampler")
    try:
        fields = ("start", "ready_ns", "end", "slot", "ready_end", "rss", "sampled_bytes", "samples")
        p.need(all(type(rec[k]) is int and rec[k] >= 0 for k in fields)
               and rec["slot"] == job["slot"] and rec["start"] < rec["ready_ns"] < rec["end"]
               and rec["rss"] > 0 and rec["samples"] > 0 and rec["ready_end"] <= len(raw), "accounting")
        p.need(rec["ready_ns"] - rec["start"] <= (reg["limits"]["startup_timeout"]+1)*10**9, "startup")
        startup(reg, job, rec, raw[:rec["ready_end"]])
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        errors.append("startup "+str(exc))
    if len(rec["calls"]) != calls(reg, job):
        errors.append("incomplete dispatch")
    last, previous = rec["ready_ns"], rec["ready_end"]
    for i in range(calls(reg, job)):
        row = dict(**job, call=i, status="unissued", valid=False)
        details.append(row)
        if i >= len(rec["calls"]):
            continue
        c = rec["calls"][i]
        result = c["result"]
        row.update(status=result.get("status", "missing"), wall_ns=result.get("wall_ns"),
                   ns=result.get(mode+"_ns"), http_status=result.get("http_status"))
        try:
            body = unpack(c["body"], reg["limits"]["max_bytes"])
            row.update(body=p.digest(body), bytes=len(body))
            p.need(c["sent"] == p.digest(case["text"].encode()) and c["case"] == job["case"], "request")
            p.need(last <= c["begin"] < c["end"] <= rec["end"] and
                   previous <= c["stderr_end"] <= len(raw), "overlap or stderr boundary")
            p.need(result["start"] == 1, "unexpected restart")
            if result["status"] in ("timeout", "memory_limit"):
                if mode == "http":
                    p.need(result["http_status"] == 503 and
                           ((result["status"] == "timeout" and body == b"query timed out") or
                            (result["status"] == "memory_limit" and
                             body.startswith(b"query needs more memory than its budget"))),
                           "unexpected HTTP resource refusal")
                else:
                    p.need(not body, "unexpected native refusal bytes")
            p.need(result["status"] == "ok", "worker "+str(row["status"]))
            upper = (reg["limits"]["timeout"]+reg["limits"]["grace"])*10**9
            p.need(type(row["ns"]) is int and type(row["wall_ns"]) is int and
                   0 < row["ns"] <= row["wall_ns"] <= min(upper, c["end"]-c["begin"]), "clock")
            rows = p.decode_rows(case, body)
            row.update(p.commitments(rows))
            if mode != "http":
                key = "id_rows" if mode == "ids" else "owned_rows"
                p.need(result[key] == len(rows), "native count")
            p.answer(case, rows, check)
            row["valid"] = True
            if getattr(check, "rank", None) and (case["id"] == "diagonal" or
                    case["id"].startswith(("hub-", "large-"))) and {"a","b"} <= set(case["variables"]):
                row["rank_witness"] = sorted(check.rank(case, rows))
                p.need(row["rank_witness"], "no repeated-star rank witness")
            row["trace"] = p.trace(case, job, raw[previous:c["stderr_end"]])
            if job["block"] < 0 and "rank_witness" in row:
                if row["trace"]["active"] and case["limit"]:
                    outer = ("a","b")[int(row["trace"]["page_first"])]
                    p.need(outer in row["rank_witness"], "trace disagrees with answer ranks")
                sample = rows
        except (KeyError, TypeError, ValueError, RecursionError, OverflowError) as exc:
            row["error"] = str(exc)
            errors.append(f"{i} {exc}")
        last, previous = c["end"], c["stderr_end"]
    if previous != len(raw):
        errors.append("late stderr")
    return dict(errors=errors, details=details, sample=sample)


def witnesses(reg, facts, check):
    """A common unknown leaf permutation must fit every successful slice."""
    if not getattr(check, "joint", None):
        return []
    groups = {}
    for job in roster(reg, "diagnose"):
        fact = facts[job["slot"]]
        if fact["errors"] or fact.get("sample") is None:
            continue
        family = job["case"].split("-")[0]
        key = job["mode"],job["arm"],family
        groups.setdefault(key,[]).append((job,fact))
    report = []
    for (mode,arm,family),entries in sorted(groups.items()):
        possible = check.joint([(reg["cases"][j["case"]],f["sample"]) for j,f in entries])
        roles = sorted(possible.keys())
        roles_used = {("a","b")[int(t["page_first"])] for _,f in entries
                      for t in [f["details"][0]["trace"]] if "page_first" in t}
        if not roles or not roles_used <= set(roles):
            for _,f in entries:
                f["errors"] = f["errors"] + ["joint orientation mismatch"]
        report.append(dict(mode=mode,arm=arm,family=family,cases=[j["case"] for j,_ in entries],
                           roles=roles,observed=sorted(roles_used),
                           ranks={role:len(mapping) for role,mapping in possible.items()}))
    return report


def cell(job):
    return job["mode"], job["case"]


def resource_failure(fact):
    details = fact["details"]
    if not details or len(details) != 1 or details[0]["status"] not in ("memory_limit", "timeout"):
        return False
    return fact["errors"] == ["0 worker "+details[0]["status"]]


def gates(reg, facts):
    """Credits are per API and case. A diagnostic failure cannot improve a ratio."""
    groups = {}
    for job in reg["jobs"]:
        if job["block"] < 0:
            groups.setdefault(cell(job), {})[job["arm"]] = facts[job["slot"]]
    result = {}
    for key, entries in groups.items():
        passing = {arm: f for arm, f in entries.items() if not f["errors"]}
        failures = [name for name in p.ARMS if name not in passing]
        orders = {f["details"][0]["order"] for f in passing.values()}
        bags = {f["details"][0]["bag"] for f in passing.values()}
        reason = "failed "+",".join(failures) if failures else ""
        allowed, matched = [], False
        if len(bags) > 1:
            reason = "bag mismatch"
        elif len(orders) > 1:
            reason = "order mismatch"
        elif not failures:
            allowed, matched = list(p.ARMS), True
        elif (reg["standalone"] and reg["cases"][key[1]]["eligibility"]
              and all(resource_failure(entries[x]) for x in failures)):
            # No speedup is computed against a diagnostic that refused resources.
            # A comparison within the enabled arms must pass the same strong
            # answer filter on every arm. One independent check per response.
            subset = [arm for arm in p.ARMS if arm in p.FLAGS and arm in passing]
            case = reg["cases"][key[1]]
            if case["oracle"] != "membership" or all(passing[x]["details"][0].get("rank_witness") for x in subset):
                allowed = subset
                reason += ", enabled arms only" if allowed else ", no eligible arm"
            else:
                reason += ", membership alone"
        result[key] = dict(matched=matched, allowed=allowed, reason=reason,
                           order=next(iter(orders)) if allowed else None,
                           bag=next(iter(bags)) if allowed else None)
    return result


def roster(reg, phase):
    return [j for j in reg["jobs"] if (j["block"] < 0) == (phase == "diagnose")]


def omitted(job, reg, reason):
    return dict(errors=[reason], details=[
        dict(**job, call=i, status="unissued", valid=False, error=reason) for i in range(calls(reg, job))])


def replay(root, reg, phase, pin, close_pin, check, diagnostic=None):
    path = root/phase
    closed = p.read(path/"close.json", close_pin)
    p.need(closed["plan"] == pin and closed["phase"] == phase and closed["diagnostic"] == diagnostic,
           "wrong phase or assignment")
    opened = p.read(path/"begin.json", closed["begin"])
    p.need(opened["plan"] == pin and opened["phase"] == phase and opened["exclusive"] is True,
           "wrong start context")
    raw = (path/"ledger.jsonl").read_bytes()
    p.need(p.digest(raw) == closed["ledger"], "ledger digest")
    ledger = [p.parse(line) for line in raw.splitlines()]
    jobs = roster(reg, phase)
    p.need(len(ledger) == len(jobs) and b"".join(map(p.wire,ledger)) == raw, "ledger roster")
    prior = opened["tick"]
    facts, procs = {}, {}
    for job, entry in zip(jobs, ledger):
        slot = job["slot"]
        p.need(entry["slot"] == slot, "ledger order")
        if "blocked" in entry:
            p.need(not folder(root,job).exists(), "blocked job has a worker receipt")
            facts[slot] = omitted(job, reg, entry["blocked"])
            procs[slot] = dict(**job, blocked=entry["blocked"])
            continue
        d = folder(root, job)
        r = p.read(d/"worker.json", entry["receipt"])
        stderr = (d/"stderr").read_bytes()
        p.need(r["slot"] == slot and p.digest(stderr) == r["log_sha"], "worker log or slot")
        p.need(prior <= r["start"] <= r["end"] <= closed["tick"], "worker overlap")
        prior = r["end"]
        result = inspect(reg, job, r, stderr, check)
        p.need(result["errors"] == entry["errors"] and
               entry["bytes"] == (d/"worker.json").stat().st_size+len(stderr), "verdict drift")
        facts[slot] = result
        procs[slot] = dict(**job, elapsed_ns=r["end"]-r["start"], ready_ns=r["ready_ns"]-r["start"],
            errors=result["errors"], **{k:r.get(k) for k in ("exit", "rss", "user_us","kernel_us",
            "sampled_bytes","samples","load_before","load_after","exception")})
    valid = not closed["drift"] and opened["boot"] == closed["boot"] == reg["host"]["boot"]
    joint = witnesses(reg,facts,check) if phase=="diagnose" else []
    return dict(valid=valid, begin=opened, close=closed, facts=facts, procs=procs,joint=joint)
