"""Reconstruct the private report and receipt ledger from the portable observations."""

from collections import Counter
import json
import re

import metrics
import protocol as p

JOB = "slot phase block position mode case arm".split()
WORK = JOB + ("state stop errors receipt bytes start_ns open_ns elapsed_ns rss exit user_us "
              "kernel_us load_before load_after launch_sha ready_sha stderr_sha").split()
CALL = JOB + ("turn driver response begin_ns end_ns ns wall_ns body_sha size "
              "native_rows http_status aborted worker_exit").split()
TEXT = set("phase mode case arm turn state stop receipt launch_sha ready_sha stderr_sha driver response body_sha".split())
ARRAY = {"errors", "load_before", "load_after"}
REASONS = {"session limit", "disk limit", "scratch retained", "executable drift", "guard failure"}
DRIVER = set(("ok timeout memory_limit unsupported syntax storage_error unexpected_result error "
              "oversized_rows oversized_bytes client_timeout transport_error invalid_answer missing unissued").split())


def digest(token):
    p.check(type(token) is str and re.fullmatch("[0-9a-f]{64}", token), "expected SHA-256")
    return token


def field(value):
    if value is None:
        return "-"
    if type(value) is list:
        return json.dumps(value, separators=(",", ":"), allow_nan=False)
    text = str(value)
    p.check(text and text != "-" and all(" " <= c <= "~" for c in text), "unsafe TSV field")
    return text


def tsv(keys, rows):
    lines = ["\t".join(keys)]
    for row in rows:
        p.check(set(row) <= set(keys), "unexpected column")
        lines.append("\t".join(field(row.get(k)) for k in keys))
    return ("\n".join(lines)+"\n").encode("ascii")


def parse(data, keys, count):
    header, *lines = data.decode("ascii").splitlines()
    p.check(header.split("\t") == keys and len(lines) == count, "wrong table or count")
    rows = []
    for line in lines:
        row = {}
        for key, value in zip(keys, line.split("\t"), strict=True):
            if value == "-":
                row[key] = None
            elif key in ARRAY:
                row[key] = p.decode(value.encode())
                p.check(type(row[key]) is list, "expected array")
            else:
                row[key] = value if key in TEXT else int(value)
        rows.append(row)
    p.check(tsv(keys, rows) == data, "noncanonical table")
    return rows


def reference_rows():
    result = []
    for case, ref in p.references().items():
        body = p.engine_body(case)
        result.append(dict(case=case, **ref, body=p.sha(body), bytes=len(body)))
    return tsv(list(result[0]), result)


def registration(meta):
    panel, blocks = meta["panel"], meta["blocks"]
    p.check(panel in p.PANELS and meta["version"] == p.VERSION and meta["kit"] == p.KIT,
            "acquisition version")
    builds = meta["builds"]
    p.check(set(builds) in ({"candidate"}, {"candidate", "stock"}), "build roles")
    stock = "stock" in builds
    for group in builds.values():
        p.check(set(group) == {"manifest", *p.MODES}, "build fields")
        for token in group.values():
            digest(token)
    if stock:
        for mode in p.MODES:
            p.check(builds["stock"][mode] != builds["candidate"][mode], "same stock binary")
    for key in ("plan", "close", "report", "begin", "ledger"):
        digest(meta[key])
    if meta["plan"] in p.ORIGINAL.values():
        p.check(meta["plan"] == p.ORIGINAL.get(panel) and blocks == 8 and stock == (panel == "A")
                and all(x["manifest"] == p.BINARY[k] for k, x in builds.items()),
                "original registration mismatch")
    if panel == "C":
        p.check(builds["candidate"]["manifest"] != p.BINARY["candidate"], "no subject controls")
    policy = p.policies(panel, stock)
    jobs = p.schedule(panel, blocks, stock)
    p.check(meta["controls"] == policy and meta["schedule"] == p.sha(p.wire(jobs))
            and meta["source_graph"] == p.GRAPH and meta["snapshot_manifest"] == p.MANIFEST
            and meta["capture"] == p.JENA and meta["queries"] == p.sha(p.wire(p.references()))
            and p.wire(meta["limits"]) == p.wire(p.LIMITS), "assignment contract")
    return dict(panel=panel, blocks=blocks, builds=builds, jobs=jobs)


def coverage(calls):
    counts = []
    for phase in ("before", "timed", "after"):
        for mode in p.MODES:
            states = Counter(c["response"] for c in calls if c["phase"] == phase and c["mode"] == mode)
            total = sum(states.values())
            issued = total - states["unissued"]
            counts.append(dict(phase=phase, mode=mode, assigned=total, issued=issued,
                               complete=states["ok"], failed=issued-states["ok"],
                               unissued=states["unissued"], timeouts=states["timeout"]+states["client_timeout"]))
    return counts


def assignment(job, row):
    p.check({k: row[k] for k in JOB} == job, "slot assignment")


def responses(job, w, pair):
    previous = w["open_ns"]
    unissued = False
    for label, c in zip(("first", "repeat"), pair, strict=True):
        assignment(job, c)
        p.check(c["turn"] == label and c["driver"] in DRIVER and
                (c["driver"] == c["response"] or (c["driver"], c["response"]) == ("ok", "invalid")),
                "response status")
        if c["response"] == "unissued":
            p.check(w["state"] != "verified" and all(c[k] is None for k in CALL[len(JOB)+3:]),
                    "unissued request has data")
            unissued = True
            continue
        p.check(w["state"] != "blocked" and not unissued and
                0 <= c["begin_ns"] < c["end_ns"] <= w["elapsed_ns"], "request boundary")
        if previous is not None:
            p.check(previous <= c["begin_ns"], "request overlap")
        previous = c["end_ns"]
        if c["body_sha"] is not None:
            digest(c["body_sha"])
            p.check(0 <= c["size"] <= p.LIMITS["max_bytes"], "body cap")
        if c["response"] != "ok":
            p.check(w["state"] == "invalid", "failure in verified worker")
            continue
        case = job["case"]
        expected = p.engine_body(case)
        native = None if job["mode"] == "http" else len(p.oracle(case))
        p.check(c["native_rows"] == native and c["body_sha"] == p.sha(expected)
                and c["size"] == len(expected), "response bytes or cardinality")
        p.check(all(c[k] is None for k in ("http_status", "aborted", "worker_exit")) and
                0 < c["ns"] <= c["wall_ns"] <= (p.LIMITS["timeout"]+p.LIMITS["grace"])*10**9 and
                c["wall_ns"] <= c["end_ns"]-c["begin_ns"], "successful clock or status")


def check_ready(w):
    n = p.LIMITS["expected_triples"]
    if w["mode"] == "http":
        value = dict(type="literal", value=str(n), datatype="http://www.w3.org/2001/XMLSchema#integer")
        response = dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=value)]))
        ready = json.dumps(response, separators=(",", ":")).encode("ascii")
    else:
        p.check(w["stderr_sha"] == p.sha(b""), "unexpected native diagnostic")
        ready = f"ready {n}\n".encode("ascii")
    p.check(w["ready_sha"] == p.sha(ready), "unexpected graph proof")


def rebuild(meta, workers, calls):
    """Invalid or incomplete sessions have coverage and never produce timing contrasts."""
    reg = registration(meta)
    p.check(len(workers) == len(reg["jobs"]) and len(calls) == 2*len(workers), "support")
    rows, ledger, launches = [], [], set()
    stop, failed, last, charged = "", False, 0, 8 << 20
    for i, (job, w) in enumerate(zip(reg["jobs"], workers, strict=True)):
        assignment(job, w)
        responses(job, w, calls[2*i:2*i+2])
        guard = job["block"] == 0 and job["position"] == 0 and failed
        if w["state"] == "blocked":
            p.check(w["stop"] in REASONS and (w["stop"] == stop if stop else
                    (w["stop"] == "guard failure") == guard) and
                    all(w[k] is None for k in WORK[len(JOB)+2:]), "blocked slot")
            stop = w["stop"]
            ledger.append(p.wire(dict(slot=i, blocked=stop)))
            rows.append(dict(**job, blocked=stop))
            continue
        p.check(not stop and not guard and w["stop"] is None, "work after closure")
        p.check(0 < w["bytes"] <= 5 << 20 and charged + (5 << 20) <= p.DISK["session_bytes"],
                "receipt budget")
        charged += w["bytes"]
        errors = w["errors"]
        p.check(type(errors) is list and all(type(e) is str for e in errors)
                and w["state"] == ("invalid" if errors else "verified"), "worker validity")
        digest(w["receipt"])
        digest(w["stderr_sha"])
        p.check(last <= w["start_ns"] and w["elapsed_ns"] > 0, "serial workers")
        last = w["start_ns"] + w["elapsed_ns"]
        if not errors:
            launch = digest(w["launch_sha"])
            p.check(launch not in launches, "reused worker launch")
            launches.add(launch)
            check_ready(w)
            p.check(0 < w["open_ns"] < w["elapsed_ns"] and
                    w["open_ns"] <= (p.LIMITS["startup_timeout"]+1)*10**9 and
                    w["exit"] == (-15 if job["mode"] == "http" else 0)
                    and w["rss"] > 0 and min(w["user_us"],w["kernel_us"]) >= 0, "worker counters")
            for k in ("load_before", "load_after"):
                p.check(len(w[k]) == 3 and all(isinstance(x, (int, float)) and x >= 0 for x in w[k]),
                        "load samples")
        if "retained scratch" in errors:
            stop = "scratch retained"
        failed |= bool(errors)
        ledger.append(p.wire(dict(slot=i, receipt=w["receipt"], errors=errors, bytes=w["bytes"])))
        keep = "errors receipt open_ns elapsed_ns rss exit user_us kernel_us load_before load_after".split()
        rows.append(dict(**job, **{k: w[k] for k in keep}))

    p.check(last <= meta["elapsed_ns"], "session timing")
    valid = not failed and not stop and meta["drift"] is None and 0 < meta["elapsed_ns"] <= p.TIME*10**9
    report = dict(valid=valid, stopped=stop, recheck_failure=meta["drift"], elapsed_ns=meta["elapsed_ns"],
                  workers=rows, plan=meta["plan"], close=meta["close"], panel=reg["panel"],
                  blocks=reg["blocks"], query_pins=p.references(), coverage=coverage(calls),
                  activation="external_required", performance_claim_allowed=False,
                  responses=dict(Counter(c["response"] for c in calls)))
    if valid:
        timing = [dict(c, analysis_ns=c["ns"]) for c in calls if c["phase"] == "timed"]
        summary, _ = metrics.compare(reg, timing, rows)
        report.update(summary)
    return report, p.sha(b"".join(ledger))
