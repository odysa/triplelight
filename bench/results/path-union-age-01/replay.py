"""Recheck each call and reconstruct the full preregistered report, without executables."""

import math

import capture as c
from capture import digest, require
# Imported only after capture.load has restored and verified this campaign's original modules.
import protocol as p
import report as registered


def positive(n):
    return type(n) is int and n > 0


def agree(saved, computed, key="report"):
    # Only the logarithmic geometric means and their copies may depend
    # on the platform math library. The archived report itself is pinned.
    if type(saved) is dict:
        require(isinstance(computed, dict) and saved.keys() == computed.keys(), key + " fields")
        for name, value in saved.items():
            agree(value, computed[name], name)
    elif type(saved) is list:
        require(type(computed) is list and len(saved) == len(computed), key + " length")
        for value, current in zip(saved, computed, strict=True):
            agree(value, current, key)
    elif type(saved) is float and key == "gm":
        require(type(computed) is float and math.isclose(saved, computed, rel_tol=4e-15), "mean")
    else:
        require(type(saved) is type(computed) and saved == computed, key + " value")


def responses(dictionary):
    out = {}
    for h, text in dictionary.items():
        data = text.encode()
        require(digest(data) == h, "response digest")
        out[h] = data
    require(len(out) == 41, "unexpected response inventory")
    return out


def observation(job, case, call, bodies, used, budget):
    api, rec = job["api"], call["record"]
    clock = api + "_ns"
    require(rec["status"] in ("ok", "memory_limit"), "status")
    ok = rec["status"] == "ok"
    fields = {"status", clock}
    body = None
    if ok:
        if api == "ids":
            fields.add("id_rows")
        h = call["body"]
        require(h in bodies, "missing body")
        used.add(h)
        body = bodies[h]
    else:
        require(call["body"] is None and case["policy"] == "pressure", "unexpected failure")
        if api == "http":
            fields.update(("http_status", "failure_body"))
            h = rec["failure_body"]
            require(h in bodies and rec["http_status"] == 503
                    and registered.worker.http_status(503, bodies[h]) == "memory_limit", "HTTP failure")
            used.add(h)
    require(fields == rec.keys() and positive(rec[clock]) and positive(call["wall"])
            and rec[clock] <= call["wall"], "invalid clock or record shape")
    score = p.judge(job, case, rec, body, call["trace"].encode("ascii"), budget)
    require(score["admissible"] and score["correct"] == ok, "trace, bag, order or failure")
    return dict(case=call["case"], phase=call["phase"], status=rec["status"],
                native=rec[clock] if ok else None, wall=call["wall"], **score)


def profile(plan, cases, sessions, bodies, used, prior, pin):
    attempts, receipts = {}, {}
    require(len(sessions) == len(plan["schedule"]), "worker count")
    for job, session in zip(plan["schedule"], sessions, strict=True):
        name = job["name"]
        require(all(job[key] == session[key] for key in ("name", "block", "api", "arm")),
                "worker assignment")
        enter, ready, leave = (session[k] for k in ("enter", "ready", "leave"))
        require(all(type(v) is int for v in (enter, ready, leave)) and prior < enter < ready < leave,
                "worker overlap")
        require(positive(session["rss"]) and session["rc"] == (0 if job["api"] == "ids" else -15),
                "worker exit or RSS")
        prior = ready
        rows = []
        for (phase, q), call in zip(p.calls(job), session["calls"], strict=True):
            require((phase, q) == (call["phase"], call["case"]), "pass or query order")
            require(positive(call["start"]) and call["start"] > prior, "overlapping calls")
            rows.append(observation(job, cases[q], call, bodies, used, plan["config"]["memory_mib"]))
            prior = call["start"] + call["wall"]
        require(prior < leave, "worker end")
        prior = leave
        receipts[name] = dict(safe=True, peak_rss_bytes=session["rss"])
        attempts[name] = rows
    report = registered.summarize(plan, cases, attempts, receipts, True)
    require(not report["comparison_errors"], "paired workload mismatch")
    return dict(pin=pin, valid=True, closed=len(sessions), unsafe=[], **report), prior


def verify(meta, data, source):
    receipt = data["acquisition"]
    c.sources(p, source, meta, receipt)
    require(receipt["seal"] == meta["seal"] and receipt["status"] == {name: 0 for name in p.PROFILE},
            "acquisition status")
    require(set(data["sessions"]) == meta["profiles"].keys() == receipt["captures"].keys()
            == p.PROFILE.keys() and meta["version"] == p.VERSION, "coverage")
    bins = c.portable_bins(p, meta["binaries"])
    bodies, used = responses(data["bodies"]), set()
    results = {}
    prior = -1
    for name in p.PROFILE:
        plan, graph, cases = p.experiment(name, bins)
        del graph
        expected = meta["profiles"][name]
        require(digest(p.wire(plan)) == expected["portable"]
                and all(expected[k] == plan[k] for k in ("cases", "graph", "triples")),
                "synthetic graph, answers or plan")
        results[name], prior = profile(plan, cases, data["sessions"][name], bodies, used, prior,
                                       expected["plan"])
    require(bodies.keys() == used, "orphaned responses")
    computed = dict(seal=meta["seal"], receipt=meta["receipt"], valid=True, results=results)
    agree(data["report"], computed)
    return results
