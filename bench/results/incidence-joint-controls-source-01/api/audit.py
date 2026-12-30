"""Replay the immutable controls and every recorded exchange without running a worker."""
import base64
from collections import Counter
import json
from pathlib import Path
from spec import (LIMITS, MODES, N, STORE, TRIPLES, listener, load, natural, need,
                  pack, pin, read, registration, request, setup_ok, sha)
import wire

EVENT = set("slot key request attempted sent start before fence error observed end after reply".split())
FAULTS = {"listener_error", "worker_exit", "malformed_frame", "wire_limit", "line_limit",
          "truncated_frame", "worker_budget", "short_write", "client_timeout", "transport_error"}


def observation(event, mode, row):
    ready = row is None
    data = base64.b64decode(event["reply"], validate=True)
    need(len(data) <= wire.MAX_FRAME and base64.b64encode(data).decode() == event["reply"],
         "reply encoding")
    issue, sent = event["attempted"], event["sent"]
    need(type(issue) is type(sent) is bool and (not sent or issue), "request issue state")
    if ready and mode == "ids":
        need(not issue, "ID opener has no request")
    if event["error"] is not None:
        error = event["error"]
        need(error in FAULTS and event["observed"] is None, "unknown fault")
        if error in {"malformed_frame", "wire_limit", "line_limit", "truncated_frame"}:
            try:
                wire.replay(data, mode, ready)
            except wire.FrameError as exc:
                need(str(exc) == error, "framing failure drift")
            else:
                raise ValueError("false framing failure")
        return dict(status=error, grade="incomplete"), None
    need(sent or (ready and mode == "ids"), "unsent query")
    parsed, body = wire.replay(data, mode, ready)
    observed = wire.grade(parsed, body, TRIPLES if ready else row["expected"])
    need(pack(observed) == pack(event["observed"]), "result grade drift")
    return observed, body


def startup_marker(log, port):
    lines = [x for x in log.splitlines(keepends=True) if b"serving SPARQL at " in x]
    return lines == [listener(port)]


def step_check(step, name, after):
    need(set(step) == {"start", "end", "exit", "shutdown", "error", "snapshot"}
         and natural(step["start"]) and natural(step["end"]) and after <= step["start"] < step["end"],
         "process order")
    code, error, action = step["exit"], step["error"], step["shutdown"]
    need(action in {"absent", "natural", "term", "kill"} and
         ((action == "absent" and code is None and error == "launch_error") or
          (action != "absent" and type(code) is int and error != "launch_error")), "process close")
    allowed = FAULTS | {"bad_ready"} if name in MODES else {"setup_timeout"}
    need(error in allowed | {None, "launch_error"}, "process reason")
    if step["snapshot"]:
        need(set(step["snapshot"]) == STORE, "stock files")
        for item in step["snapshot"].values():
            need(set(item) == {"sha256", "bytes", "inode", "device", "mtime", "ctime"} and
                 pin(item["sha256"]) and all(natural(v) for k, v in item.items() if k != "sha256")
                 and 0 < item["bytes"] <= LIMITS["stderr_bytes"], "stock receipt")
    else:
        need(step["snapshot"] is None, "missing snapshot")


def empty(mode, row, cause):
    return dict(mode=mode, position=row["position"], key=row["key"], scope=row["scope"],
                expected=row["expected"], query=row["query"], attempted=False, sent=False,
                grade="unchecked", status="unissued", reason=cause, strategies={})


def session(mode, step, folder, rows, port, files, bodies):
    if step is None or step["error"] == "launch_error":
        reason = "blocked" if step is None else "launch_error"
        return [empty(mode, r, reason) for r in rows], dict(healthy=False, cause=reason)
    log = read(folder/(mode+".err"))
    name = mode+".jsonl"
    files.add(name)
    events = read(folder/name, 32 << 20).splitlines(keepends=True)
    need(1 <= len(events) <= N+1, "session length")
    last, previous = step["start"], 0
    observed = []
    stop = None
    outside = bytearray()
    for slot, raw in enumerate(events):
        event = json.loads(raw)
        row = rows[slot-1] if slot else None
        need(pack(event) == raw and set(event) == EVENT and stop is None and
             event["key"] == (row["key"] if slot else "ready")
             and natural(event["slot"]) and event["slot"] == slot, "event identity or retry")
        expected_request = request(mode, port, row["text"] if slot else None)
        need(event["request"] == sha(expected_request), "frozen request")
        start, end = event["start"], event["end"]
        a, b, c = event["before"], event["fence"], event["after"]
        need(all(map(natural, (a,b,c,start,end))) and previous <= a <= b <= c <= len(log)
             and last <= start < end <= step["end"], "event boundaries")
        outside.extend(log[previous:a])
        if slot or mode == "ids":
            need(a == b, "unexpected fence")
        elif event["attempted"]:
            need(startup_marker(log[:b], port), "request before loopback listener")
        info, payload = observation(event, mode, row)
        last, previous = end, c
        stop = event["error"]
        if not slot:
            ready = info
            if not stop and info["grade"] not in ("ready", "match"):
                stop = "bad_ready"
            continue
        result = empty(mode, row, None)
        result.update(info, attempted=event["attempted"], sent=event["sent"],
                      capture_ns=end-start, receipt=sha(raw+log[a:c]), **wire.trace(log[a:c]))
        observed.append(result)
        if info["status"] == "ok":
            bodies[mode][row["key"]+".srj"] = payload
    outside.extend(log[previous:])
    need(stop == step["error"] and (stop or len(observed) == N), "unexplained stop")
    observed.extend(empty(mode, r, stop) for r in rows[len(observed):])
    close_ok = ((step["shutdown"], step["exit"]) == ("natural", 0) if mode == "ids"
                else step["shutdown"] == "term" and step["exit"] in (-15, 0))
    listener_ok = (startup_marker(log, port) if mode == "http" else b"serving SPARQL at " not in log)
    stdout_clear = read(folder/(mode+".out")) == b""
    clean = not any(x.startswith((b"segment_", b"coarse_", b"audit-")) for x in log.splitlines())
    healthy = close_ok and not stop and stdout_clear and listener_ok and clean
    return observed, dict(healthy=healthy, cause=stop, ready=ready, stdout_clear=stdout_clear,
                          listener_ok=listener_ok, stock_only=clean, shutdown_ok=close_ok,
                          outside_trace=wire.trace(outside))


def table(fields, rows):
    lines = ["\t".join(fields)]
    for row in rows:
        values = []
        for k in fields:
            v = row.get(k)
            if isinstance(v, dict):
                v = ",".join(f"{name}={n}" for name, n in sorted(v.items())) or None
            text = "-" if v is None else str(int(v)) if isinstance(v, bool) else str(v)
            need(text and not any(c.isspace() for c in text), "TSV cell")
            values.append(text)
        lines.append("\t".join(values))
    return ("\n".join(lines)+"\n").encode()


def counters(rows):
    return dict(assigned=len(rows), sent=sum(r["sent"] for r in rows),
                attempted=sum(r["attempted"] for r in rows),
                statuses=Counter(r["status"] for r in rows),
                grades=Counter(r["grade"] for r in rows),
                reasons=Counter(r["reason"] for r in rows if r["reason"]),
                with_trace=sum(bool(r["strategies"]) for r in rows),
                no_trace_match=sum(r["grade"] == "match" and not r["strategies"] for r in rows),
                invalid_trace_lines=sum(r.get("invalid_lines", 0) for r in rows),
                strategy_events=Counter({k: sum(r["strategies"].get(k, 0) for r in rows)
                                         for k in sorted({k for r in rows for k in r["strategies"]})}))


def reports(calls, health, generation):
    positions = [r for mode in MODES for r in calls[mode]]
    aligned = []
    for left, right in zip(calls["ids"], calls["http"], strict=True):
        typed = all(r["grade"] in ("match", "mismatch") for r in (left, right))
        state = ("not_both_typed" if not typed else
                 "different" if left["value"] != right["value"] else
                 "both_match" if left["grade"] == "match" else "same_wrong_value")
        aligned.append(dict(key=left["key"], expected=left["expected"], state=state,
                            ids=left["grade"], http=right["grade"], ids_value=left.get("value"),
                            http_value=right.get("value"), wire_equal=left["body_sha256"] ==
                            right["body_sha256"] if typed else None))
    complete = generation and all(h["healthy"] for h in health.values())
    summary = dict(generation_stable=generation, sessions=health,
                   assigned=len(positions), all_sessions_complete=complete,
                   accepted=complete and all(r["grade"] == "match" for r in positions),
                   agreement=Counter(r["state"] for r in aligned),
                   api={mode:counters(calls[mode]) for mode in MODES},
                   missing_predicate={mode:counters([r for r in calls[mode]
                                                     if r["key"].startswith("missing.")]) for mode in MODES})
    fields = ("mode position key scope expected attempted sent status http_code ids_ns rows bytes "
              "grade reason value strategies bgp_out_sum invalid_lines capture_ns query body_sha256 receipt")
    return {"summary.json": pack(summary), "positions.tsv": table(fields.split(), positions),
            "paired.tsv": table(list(aligned[0]), aligned)}, summary


def derive(folder, rows, source, kit, anchors=None):
    plan = load(folder/"plan.json")
    root = Path(plan["root"])
    need(root.is_absolute(), "acquisition root")
    check = registration(kit, rows, plan["binaries"], plan["build_pin"], root,
                         plan["port"], sha(read(source/"tiny.nt")))
    need(pack(plan) == pack(check), "plan drift")
    if anchors is not None:
        for k in MODES:
            need(plan["binaries"][k]["sha256"] == pin(anchors[k]), "wrong binary")
        need(plan["build_pin"] == anchors["build"], "build receipt")
    files = {"plan.json", "receipts.json"}
    receipt = load(folder/"receipts.json")
    need(set(receipt) == {"steps", "binary_stable", "fixture_stable"}
         and all(type(receipt[k]) is bool for k in ("binary_stable", "fixture_stable")),
         "session schema")
    steps = receipt["steps"]
    need(set(steps) <= {"build", "inspect", *MODES}, "extra process")
    generation = receipt["binary_stable"] and receipt["fixture_stable"]
    allowed = True
    end = 0
    for name in ("build", "inspect", *MODES):
        need((name in steps) == allowed, "unexplained process")
        if not allowed:
            continue
        step = steps[name]
        step_check(step, name, end)
        end = step["end"]
        files.update((name+".out", name+".err"))
        if name not in MODES:
            allowed = setup_ok(name, step, read(folder/(name+".out")))
        allowed = allowed and step["snapshot"] == steps["build"]["snapshot"]
        generation &= allowed
    health, calls, bodies = {}, {}, {m: {} for m in MODES}
    for mode in MODES:
        calls[mode], health[mode] = session(mode, steps.get(mode), folder, rows,
                                           plan["port"], files, bodies)
    derived, summary = reports(calls, health, generation)
    return files, derived, summary, bodies
