"""Offline check of every assigned observation, with explicit unattempted and invalid cells."""

from collections import Counter
from math import ceil
from pathlib import Path
from statistics import geometric_mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))
import worker
import protocol as p
from accounting import search, interpretation, probe_deltas

from suite import wire, digest, require


def one(path):
    return p.read(path.read_bytes())


def integer(t):
    return type(t) is int and t > 0


def response(out, h, folder="bodies"):
    if h is None:
        return None
    require(type(h) is str and len(h) == 64 and all(x in "0123456789abcdef" for x in h), "body key")
    path = out / folder / h
    require(path.stat().st_size <= p.BYTES, "body limit")
    data = path.read_bytes()
    require(digest(data) == h, "body changed")
    return data


def replay(out, start, plan, job, cases, clock, attempts):
    """Audit one session. Missing receipts keep prefix attempts visible and invalidate all timing."""
    d = out / job["name"]
    original = Path(start["output"])
    jobpin = start["pin"]
    if not (d / "launch.json").exists():
        require(
            not (d / "samples.jsonl").exists() and not (d / "receipt.json").exists(), "orphaned session"
        )
        return None, clock
    launch = one(d / "launch.json")
    require(launch["pin"] == jobpin and wire(launch["job"]) == wire(job), "wrong job")
    require(launch["argv"] == p.launch(plan, job, original, launch["port"]), "argv changed")
    require(launch["env"] == p.environment(plan, original / job["name"] / "scratch", job), "env changed")
    require(integer(launch["enter_ns"]) and launch["enter_ns"] > clock, "overlap")
    clock = launch["enter_ns"]
    raw = (d / "samples.jsonl").read_bytes() if (d / "samples.jsonl").exists() else b""
    log = (d / "stderr").read_bytes() if (d / "stderr").exists() else b""
    lines = raw.splitlines(keepends=True)
    receipt = d / "receipt.json"
    if not receipt.exists():
        attempts[job["name"]] = [dict(missing_receipt=True) for line in lines]
        return None, clock
    end = one(receipt)
    require(end["log_sha"] == digest(log) and end["samples_sha"] == digest(raw), "log changed")
    require(len(lines) == end["attempted"], "attempt count")
    cursor = end.get("initial_stderr", 0)
    prefix = log[:cursor]
    require(type(cursor) is int and 0 <= cursor <= len(log), "stderr prefix")
    if lines:
        require(integer(end["ready_ns"]) and end["ready_ns"] > clock, "readiness")
        clock = end["ready_ns"]
    calls = list(p.calls(job))
    require(len(lines) <= len(calls), "extra attempt")
    rows = []
    for rawline, (phase, q) in zip(lines, calls):
        line = p.read(rawline)
        require((line["phase"], line["case"]) == (phase, q), "order changed")
        begin, stop = line["start_ns"], line["end_ns"]
        require(integer(begin) and integer(stop) and clock < begin < stop, "invalid clock")
        clock = stop
        pos = line["stderr_end"]
        require(type(pos) is int and cursor <= pos <= len(log), "stderr offset")
        rec = line["record"]
        failed_http = job["api"] == "http" and (
            "http_status" in rec or rec["status"] == "invalid_answer"
        )
        require(("failure_body" in rec) == failed_http, "error body receipt")
        if failed_http:
            error = response(out, rec["failure_body"], "errors")
            require(error is not None and line["body"] is None, "missing HTTP failure bytes")
            if "http_status" in rec:
                require(
                    rec["http_status"] != 200
                    and worker.http_status(rec["http_status"], error) == rec["status"],
                    "HTTP failure classification",
                )
        score = p.judge(
            job,
            cases[q],
            rec,
            response(out, line["body"]),
            log[cursor:pos],
            plan["config"]["memory_mib"],
        )
        require(wire(score) == wire(line["score"]), "verdict changed")
        if rec["status"] == "ok":
            native = rec[job["api"] + "_ns"]
            require(
                integer(native) and native <= stop - begin and not rec.get("aborted"), "native clock"
            )
        else:
            native = None
        rows.append(
            dict(case=q, phase=phase, status=rec["status"], native=native, wall=stop - begin, **score)
        )
        cursor = pos
    attempts[job["name"]] = rows
    expected = -15 if job["api"] == "http" else 0
    if end["safe"]:
        require(
            len(rows) == len(calls)
            and end["rc"] == expected
            and end["forced"] is False
            and integer(end["peak_rss_bytes"])
            and integer(end["pid"])
            and "error" not in end
            and b"DIAGONAL342" not in prefix + log[cursor:],
            "unclean session",
        )
    require(
        end["admissible"] is (end["safe"] and all(x["admissible"] for x in rows)), "admission changed"
    )
    require(integer(end["leave_ns"]) and end["leave_ns"] > clock, "exit clock")
    return end, end["leave_ns"]


def distribution(ns):
    if not ns:
        return None
    ordered = sorted(ns)
    return dict(
        count=len(ns),
        sum_ns=sum(ns),
        serial_qps=len(ns) * 1e9 / sum(ns),
        **{f"p{k}_ns": ordered[ceil(k * len(ns) / 100) - 1] for k in (50, 95, 99)},
    )


def estimate(data, blocks, names, permit, arms):
    per_arm = {}
    needed = len(blocks) * len(names)
    complete = True
    for arm in arms:
        rows = [data.get((block, arm, q)) for block in blocks for q in names]
        valid = [r for r in rows if r and r.get("correct")]
        counts = Counter("blocked" if row is None else row.get("verdict", "unverified") for row in rows)
        per_arm[arm] = dict(assigned=needed, correct=len(valid), verdicts=counts)
        complete &= len(valid) == needed
    result = dict(by_arm=per_arm)
    if not (permit and complete and needed):
        return result
    result["clocks"] = {}
    for axis in ("native", "wall"):
        services = {}
        totals = {}
        for arm in arms:

            def sample(b, q):
                return data[b, arm, q][axis]

            services[arm] = distribution([sample(b, q) for b in blocks for q in names])
            totals[arm] = [sum(sample(b, q) for q in names) for b in blocks]
        ratios = {}
        for a, b in (("K", "G"), ("U", "W"), ("U", "K"), ("W", "G")):
            if a not in arms or b not in arms:
                continue
            quotient = [x / y for x, y in zip(totals[a], totals[b], strict=True)]
            ratios[a + "_over_" + b] = dict(per_block=quotient, gm=geometric_mean(quotient))
        result["clocks"][axis] = dict(latency=services, block_totals_ns=totals, ratio=ratios)
    return result


def strata(cases, names):
    """Prespecified by the RDF family, before any activation or timing evidence."""
    groups = {}
    for name in names:
        shape = cases[name]["stats"]
        if cases[name]["group"].startswith("fan"):
            kind = cases[name]["group"]
        elif shape["arms"] == 2:
            kind = "binary_nonempty" if shape["candidates"] else "binary_empty"
        else:
            kind = "other_arity"
        groups.setdefault(kind, []).append(name)
    return groups


def hypotheses(profile, events):
    """Predictions can fail without erasing a valid measurement."""
    results = []
    if profile == "ordinary":
        return results
    indexed = {(r["api"], r["arm"], r["case"]): r for r in events}
    if profile == "fan":
        names = [f"fan{n:04d}" + suffix for n in p.fan.SIZES for suffix in ("", "_swapped")]
    else:
        names = ["cap65535", "cap65536"]
    for api in p.APIS:
        for arm in ("K", "G"):
            for name in names:
                row = indexed.get((api, arm, name)) or {}
                event = row.get("event") or {}
                mechanism = row.get("interpretation") or {}
                direct = event.get("status") == "accepted" and row.get("verdict") == "match"
                if name == "cap65536" and arm == "K":
                    claim = "lowlink_ceiling"
                    support = (
                        event.get("stack_full") == 1
                        and mechanism.get("stack_capacity") == 65535
                        and event.get("active_peak") == 65535
                        and event.get("domain_complete") == 1
                    )
                elif profile == "fan":
                    claim = "physical_seek_prediction_and_shape"
                    support = (
                        direct
                        and mechanism.get("shape_match")
                        and mechanism.get("observed_minus_predicted") == 0
                    )
                else:
                    claim, support = "direct_match", direct
                results.append(
                    dict(
                        api=api,
                        arm=arm,
                        case=name,
                        claim=claim,
                        direct=direct,
                        observed=bool(event),
                        supported=bool(support),
                    )
                )
    return results


def summarize(plan, cases, attempts, receipts, valid):
    arms = plan["arms"]
    coverage = Counter(assigned=plan["assigned"], attempted=0, blocked=0, correct=0, unverified=0)
    events = []
    failures = []
    matrix = {(api, phase): {} for api in p.APIS for phase in ("first", "repeat")}
    rss = {f"{api}_{arm}": [] for api in p.APIS for arm in arms}
    diagnosis_rss = {}
    admission = {
        k: Counter(
            assigned=0,
            correct=0,
            direct_match=0,
            accepted=0,
            declined=0,
            declined_correct=0,
            memory_limit=0,
            unavailable=0,
            unverified=0,
            blocked=0,
            stack_full=0,
            stack_full_correct=0,
            stack_full_memory_limit=0,
            stack_full_other=0,
        )
        for k in rss
    }
    for job in plan["schedule"]:
        name = job["name"]
        end = receipts.get(name)
        rows = attempts.get(name, [])
        api, arm, block = job["api"], job["arm"], job["block"]
        all_calls = list(p.calls(job))
        require(len(rows) <= len(all_calls), "spurious extra attempts")
        key = api + "_" + arm
        counts = admission[key]
        if end and end["safe"]:
            if block:
                rss[key].append(end["peak_rss_bytes"])
            else:
                diagnosis_rss[key] = end["peak_rss_bytes"]
        for i, (phase, q) in enumerate(all_calls):
            where = dict(job=name, api=api, arm=arm, phase=phase, case=q)
            if not block:
                counts["assigned"] += 1
            if i >= len(rows):
                if not block:
                    counts["blocked"] += 1
                coverage["blocked"] += 1
                failures.append(dict(**where, reason="blocked"))
                continue
            coverage["attempted"] += 1
            r = rows[i]
            if r.get("missing_receipt"):
                if not block:
                    counts["unverified"] += 1
                coverage["unverified"] += 1
                failures.append(dict(**where, reason="missing_receipt"))
            else:
                if r["correct"]:
                    coverage["correct"] += 1
                else:
                    failures.append(dict(**where, reason=r["verdict"], trace_error=r.get("trace_error")))
                if not block:
                    mode = (r.get("event") or {}).get("status", "unavailable")
                    counts[mode] += 1
                    counts["correct"] += int(r["correct"])
                    counts["direct_match"] += int(mode == "accepted" and r["correct"])
                    counts["memory_limit"] += int(r["status"] == "memory_limit")
                    counts["declined_correct"] += int(mode == "declined" and r["correct"])
                    if (r.get("event") or {}).get("stack_full"):
                        counts["stack_full"] += 1
                        if r["correct"]:
                            counts["stack_full_correct"] += 1
                        elif r["status"] == "memory_limit":
                            counts["stack_full_memory_limit"] += 1
                        else:
                            counts["stack_full_other"] += 1
                    events.append(
                        dict(
                            **where,
                            status=r["status"],
                            verdict=r["verdict"],
                            event=r.get("event"),
                            payload=search(r.get("event")),
                            interpretation=interpretation(r.get("event"), arm, q),
                        )
                    )
            if block:
                matrix[api, phase][block, arm, q] = r
    coverage["failed"] = coverage["attempted"] - coverage["correct"] - coverage["unverified"]
    require(coverage["attempted"] + coverage["blocked"] == coverage["assigned"], "coverage drift")
    blocks = list(range(1, plan["config"]["blocks"] + 1))
    names = sorted(k for k, v in cases.items() if v["group"])
    errors = p.compare_markers(events)
    permit = (
        valid
        and not errors
        and plan["profile"] != "stress"
        and coverage["correct"] == coverage["assigned"]
    )
    results = {}
    if blocks:
        for (api, phase), data in matrix.items():
            all_rows = estimate(data, blocks, names, permit, arms)
            per_case = {q: estimate(data, blocks, [q], permit, arms) for q in names}
            partition = {
                k: dict(queries=qs, **estimate(data, blocks, qs, permit, arms))
                for k, qs in strata(cases, names).items()
            }
            panel = dict(native=api + "_ns", overall=all_rows, cases=per_case, strata=partition)
            if permit:
                worst = {}
                for name in all_rows["clocks"]["native"]["ratio"]:
                    values = [
                        (v["clocks"]["native"]["ratio"][name]["gm"], q) for q, v in per_case.items()
                    ]
                    low, q = min(values)
                    worst[name] = dict(
                        case=q,
                        gm=low,
                        slower_cases=sum(g < 1 for g, _ in values),
                        all_losses=[dict(case=label, gm=g) for g, label in sorted(values) if g < 1],
                    )
                panel["worst_native"] = worst
            results[api + "_" + phase] = panel
    return dict(
        coverage=coverage,
        comparison_errors=errors,
        failures=failures,
        diagnostic=events,
        probe_deltas=probe_deltas(events),
        hypotheses=hypotheses(plan["profile"], events),
        timing=results,
        worker_rss_bytes=rss,
        diagnostic_rss_bytes=diagnosis_rss,
        diagnostic_admission=admission,
        timing_evidence=bool(permit and blocks),
    )


def audit(folder, pin, out):
    plan, cases = p.load(folder, pin)
    start = one(out / "start.json")
    require(start["pin"] == pin, "wrong experiment")
    original = Path(start["output"])
    final = one(out / "final.json") if (out / "final.json").exists() else None
    attempts = {}
    receipts = {}
    clock = 0
    tail = False
    for job in plan["schedule"]:
        receipt, clock = replay(out, start, plan, job, cases, clock, attempts)
        if receipt is not None:
            require(not tail, "job after missing receipt")
            receipts[job["name"]] = receipt
        else:
            tail = True
    valid = False
    if final:
        require(final["pin"] == pin and final["assigned"] == plan["assigned"], "final pin or assignment")
        if final.get("rechecked"):
            for step in ("build", "verify"):
                require(
                    one(out / (step + ".launch"))
                    == dict(
                        env=p.environment(plan, original / "scratch"),
                        argv=p.setup(plan, Path(start["plan"]) / "graph.nt", original, step),
                    )
                    and one(out / (step + ".json")) == {"rc": 0},
                    "setup not verified",
                )
            require(
                one(out / "snapshot.json") == one(out / "snapshot-after.json") != {}, "snapshot drift"
            )
            require(
                final["closed"] == len(receipts)
                and final["attempted"] == sum(map(len, attempts.values())),
                "final count",
            )
            require(
                final["admissible"]
                is (not final["comparison_errors"] and all(x["admissible"] for x in receipts.values())),
                "final verdict",
            )
            require(
                {k: v for k, v in start["host"].items() if k != "utc"}
                == {k: v for k, v in final["host"].items() if k != "utc"},
                "host drift",
            )
            valid = not tail and final["admissible"] and "error" not in final
    replayed = summarize(plan, cases, attempts, receipts, valid)
    if final and final.get("rechecked"):
        require(final["comparison_errors"] == replayed["comparison_errors"], "probe comparison drift")
    return dict(
        pin=pin,
        valid=valid and not replayed["comparison_errors"],
        closed=len(receipts),
        unsafe=[k for k, v in receipts.items() if not v["safe"]],
        **replayed,
    )
