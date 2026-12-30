"""Replay assignment, answer and measurement gates before any comparison."""

from collections import Counter, defaultdict
import re

import contract as p
from contract import require
import historical
import observed


def counters(c, job, case):
    receipt = c["factor"]
    observed.validate(receipt)
    require(receipt["scope"] == ("verbatim" if c["valid"] else "empty"), "trace scope")
    trace = c["trace"]
    observed.verify_path(
        job, dict(case, total=p.TOTAL[case["id"]]), dict(c, trace=dict(trace, **observed.STATIC)), True
    )
    parsed = observed.trace(job, case, receipt.get("line", "").encode("ascii"))
    require(p.wire(observed.clean(parsed)) == p.wire(trace), "trace disagreement")


def answer(c, index, job, case, prior, valid):
    require(c["warmup"] is False and type(c["index"]) is int and c["index"] == index, "call order")
    require(
        c["valid"] is valid and c["status"] == c["reason"] == ("ok" if valid else "memory_limit"),
        "call result",
    )
    fields = {
        "index",
        "warmup",
        "valid",
        "status",
        "reason",
        "api_ns",
        "wall_ns",
        "exchange_ns",
        "gap_ns",
        "body",
        "bytes",
    }
    for name in ("api_ns", "wall_ns", "exchange_ns", "gap_ns", "bytes"):
        p.integer(c[name], 0, 1 << 64)
    require(0 < c["api_ns"] <= c["wall_ns"] <= c["exchange_ns"] and c["wall_ns"] <= 34 * 10**9, "clock")
    require(re.fullmatch("[0-9a-f]{64}", c["body"]), "response digest")
    if valid:
        fields.update(("columns", "order", "bag", "rows", "roles", "bag_roles"))
        require(
            c["columns"] == ["x1", "x2", "x3"]
            and c["rows"] == case["orientations"][0]["rows"]
            and 0 < c["bytes"] <= 65536,
            "projection",
        )
        for name, key in (("order", "roles"), ("bag", "bag_roles")):
            allowed = [k for k, v in enumerate(case["orientations"]) if v[name] == c[name]]
            require(allowed and c[key] == allowed, "reference fingerprint")
    else:
        http = job["api"] == "http"
        if http:
            fields.add("http_status")
        require(
            job["phase"] == "diag"
            and c.get("http_status") == (503 if http else None)
            and c["bytes"] == (94 if http else 0),
            "refusal",
        )
    if job["phase"] == "diag":
        fields.update(("factor", "trace"))
        counters(c, job, case)
    else:
        flags = ("same_order", "same_bag", "same_body")
        fields.update(flags)
        require(
            prior["ok"]
            and all(c[k] is True for k in flags)
            and all(c[k] == prior["details"][0][k] for k in ("columns", "order", "bag", "body")),
            "diagnostic drift",
        )
    require(set(c) == fields, "call schema")


def resources(item, job, hook, resident):
    require(set(item) == {"job", "ok", "reason", "details", "exit", *p.USAGE}, "process schema")
    for k in p.USAGE:
        p.integer(item[k], 0, (1 << 64) - 1)
    require(item["exit"] == (-15 if job["api"] == "http" else 0), "teardown")
    require(
        item["rss_bytes"] > 0 and item["samples"] > 0 and item["scratch_peak"] == 0, "resource counters"
    )
    for k in ("rchar", "io_read"):
        require(item[f"last_{k}_bytes"] >= item[f"ready_{k}_bytes"], "I/O observations")
    timed = job["phase"] == "timed"
    require(
        hook is not None
        and hook["slot"] == str(job["slot"])
        and hook["cap_bytes"] == str(12 << 30)
        and hook["passes"] in (("1", "2", "3") if timed else ("0",)),
        "cache hook",
    )
    require(
        {k: v for k, v in hook.items() if k.startswith("resident_")}
        == {k: ("0" if timed else "") for k in resident},
        "cache coverage",
    )
    calls = item["details"]
    span = sum(c["exchange_ns"] + c["gap_ns"] for c in calls) - calls[0]["gap_ns"]
    require(
        item["call_span_ns"] == span
        and item["startup_ns"] > 0
        and item["startup_ns"] + calls[0]["gap_ns"] + span <= item["worker_ns"],
        "process duration",
    )
    require(0 < int(hook["hook_ns"]) <= item["elapsed_ns"] - item["worker_ns"], "prelaunch duration")


def checked(run, packet, hooks):
    cases, jobs = p.register(run, packet)
    require(len(jobs) == len(packet["workers"]), "assignment count")
    resident = p.resident_fields(packet["inventory"])
    hook = iter(hooks)
    results = []
    signatures = {}
    traces = {}
    for job, item in zip(jobs, packet["workers"], strict=True):
        require(
            p.wire(item["job"]) == p.wire(job) and len(item["details"]) == job["calls"], "assignment"
        )
        timed = job["phase"] == "timed"
        prior = results[job["diagnostic"]] if timed else None
        blocked = timed and not prior["ok"]
        valid = p.policy(job["arm"]) != "off"
        require(
            item["ok"] is valid
            and item["reason"] == ("ok" if valid else "blocked" if blocked else "memory_limit"),
            "gate",
        )
        row = dict(item, slot=job["slot"])
        if blocked:
            require(set(item) == {"job", "ok", "reason", "details"}, "blocked resources")
            row["blocked"] = "diagnostic"
        for k, c in enumerate(item["details"]):
            if blocked:
                require(
                    p.wire(c)
                    == p.wire(
                        dict(index=k, reason="unissued", status="unissued", valid=False, warmup=False)
                    ),
                    "unissued call",
                )
                continue
            idx = job["case"]
            answer(c, k, job, packet["cases"][idx], prior, valid)
            if valid:
                signature = tuple(c[key] for key in ("order", "bag", "body", "rows"))
                require(
                    signatures.setdefault(idx, signature) == signature, "cross-arm or API difference"
                )
                if not timed:
                    work = {k: v for k, v in c["trace"].items() if k != "us"}
                    require(traces.setdefault((idx, job["arm"]), work) == work, "API counter drift")
        if not blocked:
            resources(item, job, next(hook, None), resident)
        results.append(row)
    require(next(hook, None) is None, "spurious cache receipt")
    require(
        len(signatures) == (3 if run == "pilot" else 13) and len(traces) == 8 * len(signatures),
        "coverage",
    )
    return cases, results


def matched(records):
    """Group by the complete treatment key. Keep all 45 assigned contrasts, including failures."""
    cells = defaultdict(list)
    for r in records:
        j = r["job"]
        if j["phase"] == "timed":
            cells[tuple(j[k] for k in (*historical.KEYS, "block"))].append(r)
    rank = {a: i for i, a in enumerate(p.ARMS)}
    for group in cells.values():
        require(Counter(r["job"]["arm"] for r in group) == Counter(p.ARMS.keys()), "ten distinct arms")
        for i, r in enumerate(group):
            for prev in group[:i]:
                control, trial = sorted((r, prev), key=lambda w: rank[w["job"]["arm"]])
                kind = historical.contrast(trial["job"], control["job"])["kind"]
                pair = dict(trial=trial["slot"], control=control["slot"], kind=kind, credited=False)
                if trial["ok"] and control["ok"]:
                    matches = {}
                    for key in ("order", "bag", "columns", "body"):
                        matches["same_" + key] = all(
                            a[key] == b[key]
                            for a, b in zip(trial["details"], control["details"], strict=True)
                        )
                    pair.update(matches)
                    if all(matches.values()):
                        pair["credited"] = True
                        for clock in ("api", "wall"):
                            a, b = (
                                sum(c[clock + "_ns"] for c in w["details"]) for w in (trial, control)
                            )
                            pair[clock + "_ratio"] = a / b
                yield pair


def reproduce(out, run, cases, records, pairs, inventory):
    """Bind the adapted replay to all fourteen archival table digests."""
    statuses = Counter(c["status"] for w in records for c in w["details"])
    qa = dict(
        trusted=True,
        complete=all(w["ok"] for w in records),
        assigned=len(records),
        blocked=sum("blocked" in w for w in records),
        passed=sum(w["ok"] for w in records),
        calls=sum(statuses.values()),
        statuses=dict(statuses),
        valid=statuses["ok"],
        timed=sum(w["ok"] and w["job"]["phase"] == "timed" for w in records),
        paired=sum(t["credited"] for t in pairs),
    )
    out.mkdir()
    historical.render(out, cases, records, qa, pairs, True)
    historical.storage(out, inventory)
    expected = p.members(p.HERE / "evidence" / run / "original.sha256", p.ANCHORS[run]["archived"])
    for key in ("README.md", "observations.json.gz"):
        expected.pop(key)
    require({f.name: p.sha(f) for f in out.iterdir()} == expected, "original table mismatch")
