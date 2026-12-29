"""Replay every assigned slot. Historical Q4 remains a wrong answer."""
from collections import Counter, defaultdict
from statistics import geometric_mean, median

import events
import oracle as o
import protocol as p
from protocol import require


def inspect_slot(job, ordinal, name, ref, fields, notes, file, end):
    index, turn, key = name
    item = dict(ordinal=ordinal, key=key, step=index+1, turn=turn, status="unverified")
    try:
        require(fields[:2] == [index, turn] and fields[3] > 0, "tick index or time")
        item.update(ns=fields[3])
        if job["api"] == "ids":
            item.update(drop_ns=fields[4])
        else:
            status, start, stop = fields[2], fields[4], fields[5]
            item.update(http=status, start_ns=start, end_ns=stop)
            require(end["ready_ns"] < start < stop <= end["exit_ns"] and stop-start == fields[3], "HTTP clock")
            require(status == 200, f"HTTP {status}")
        require(file.stat().st_size <= p.SETTINGS["max_response"], "answer limit")
        actual = o.inspect(file.read_bytes())
        item.update(actual)
        if job["api"] == "ids":
            require(fields[2] == actual["rows"], "native row count")
        status = o.compare(actual, ref[key])
        if status != "exact" and job["suite"] == "bi11" and key == p.Q4 and (
                actual["typed_sha256"] == p.DATABASES["bi11"]["prior_q4"] and actual["rows"] == 10):
            status = "historical_q4"
        item.update(status=status)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, AttributeError) as exc:
        item["answer_error"] = str(exc)
    try:
        item["trace"] = events.route(job, index, turn, key, notes)
    except ValueError as exc:
        item["trace_error"] = str(exc)
    return item


def sidecar_ok(job, end):
    before, after = end["before"], end["after"]
    if job["api"] == "http":
        return before is after is None
    if not after or not (88 < after["bytes"] <= 1 << 30 and len(after["payload"]) == 64):
        return False
    return (before == after) if job["opening"] == "reopen" else before is None


def audit(plan, job, folder):
    jobs = p.calls(job)
    samples = []
    result = dict(job=job, samples=samples, qualified=False)
    try:
        require(folder.is_dir(), "not launched")
        launch = p.read(folder / "launch.json")
        require(launch == p.command(plan, job, launch["port"]), "launch mismatch")
        end = p.read(folder / "exit.json")
        result.update(end=end)
        opening, groups, tail = events.split(job, (folder / "stream").read_bytes())
        result.update(engine_open_ns=opening)
        refs = plan["references"][job["suite"]]
        for i, (name, (tick, notes)) in enumerate(zip(jobs, groups)):
            file = folder / "answers" / f"{name[0]}-{name[1]}.json"
            samples.append(inspect_slot(job, i, name, refs, tick, notes, file, end))
        require(len(groups) == len(jobs) and not tail, "incomplete, extra tick or dangling trace")
        require({f.name for f in (folder/"answers").iterdir()} ==
                {f"{i}-{t}.json" for i, t, _ in jobs}, "unassigned or missing body")
        require("error" not in end and "stats_error" not in end and not end["forced"]
                and end["rc"] == (-15 if job["api"] == "http" else 0)
                and end["rss_bytes"] > 0 and end["pid"] > 0, "worker failure")
        require(sidecar_ok(job,end), "unexpected statistics state")
        elapsed = end["exit_ns"] - end["start_ns"]
        require(opening is not None and 0 <= opening <= elapsed + 5_000_000, "startup clock")
        if job["api"] == "http":
            times = [end["ready_ns"]] + [v for r in samples for v in (r["start_ns"],r["end_ns"])]
            require(end["start_ns"] < times[0] and times == sorted(times) and len(set(times)) == len(times),
                    "overlap")
        require(0 < sum(s["ns"] for s in samples) <= elapsed, "elapsed envelope")
        require(all(s["status"] in ("exact", "historical_q4") and "trace_error" not in s
                    for s in samples), "trace or answer discrepancy")
        result["qualified"] = True
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
        result.update(issue=str(exc))
    n = len(samples)
    for i, (slot, turn, key) in enumerate(jobs[n:], n):
        attempted = ((folder / "answers" / f"{slot}-{turn}.json").is_file()
                     or (i == n and (folder / "stream").exists()))
        samples.append(dict(ordinal=i, key=key, step=slot+1, turn=turn,
                            status="unverified" if attempted else "blocked"))
    return result


def review(plan, work, timed):
    expected = [j for j in plan["schedule"] if (j["phase"] == "timed") == timed]
    sessions = []
    problems = []
    last = 0
    stats = {}
    checks = defaultdict(set)
    paths = defaultdict(dict)
    counts = Counter()
    for job in expected:
        name = job["name"]
        result = audit(plan, job, work / "captures" / name)
        sessions.append(result)
        for s in result["samples"]:
            counts[s["status"]] += 1
            if s["key"] == p.Q4:
                checks[job["suite"]].add(s["status"])
        if not result["qualified"]:
            problems.append([name, result["issue"]])
            continue
        end = result["end"]
        if end["start_ns"] <= last:
            problems.append([name, "overlapping sessions"])
        last = end["exit_ns"]
        if job["opening"] == "reopen" and end["before"] != stats.get(job["store"]):
            problems.append([name, "reopen identity"])
        stats[job["store"]] = end["after"]
        if not timed:
            key = (job["suite"], job["phase"], job["api"])
            paths[key][job["arm"]] = [r["trace"] for r in result["samples"]]
    for suite, values in checks.items():
        if len(values) != 1:
            problems.append([suite, "mixed Q4 outcomes"])
    activations = {}
    for key, arms in paths.items():
        suite, phase, api = key
        if set(arms) != set(p.ARM):
            problems.append([key, "incomplete diagnostic crossover"])
            continue
        # Compare the cache ledgers, strategy and physical cut. Selector proof
        # and clock are arm-specific and checked independently per request.
        for slot, (stock, off, forced, adaptive) in enumerate(zip(
                *(arms[arm] for arm in "SOJA"), strict=True)):
            def state(trace):
                return {k:v for k,v in trace.items() if k not in ("microseconds", "gate", "guard")}
            if any(trace["columns"] != stock["columns"] for trace in (off, forced, adaptive)):
                problems.append([key, slot, "single-column drift"])
            if state(stock) != state(off):
                problems.append([key, slot, "omitted selector drift"])
            baseline = forced if suite == "bi11" or slot == 0 else off
            if state(adaptive) != state(baseline):
                problems.append([key, slot, "adaptive activation drift"])
        for arm, samples in arms.items():
            activations["-".join([suite, phase, api, arm])] = dict(
                strategies=Counter(t.get("strategy","control") for t in samples),
                pair=Counter(pair["status"] for t in samples for pair in t.get("pair", [])),
                columns_gate=sum(t.get("gate") == "columns" for t in samples))
    assigned = sum(len(p.calls(j)) for j in expected)
    require(sum(counts.values()) == assigned, "lost assignments")
    return dict(assigned=assigned, statuses=counts, qualified=not problems, issues=problems,
                activations=activations,
                strict=not problems and counts["exact"] == assigned, sessions=sessions,
                q4={s: sorted(v) for s,v in checks.items()})


def metrics(session):
    job, end = session["job"], session["end"]
    opened = (end["ready_ns"] - end["start_ns"] if job["api"] == "http"
              else session["engine_open_ns"])
    row = dict(ready_ns=opened, rss_bytes=end["rss_bytes"])
    for turn, prefix in enumerate(("first_", "repeat_")):
        samples = [s for s in session["samples"] if s["turn"] == turn]
        require([s["key"] for s in samples] == p.TARGET, "modified timing panel")
        ns = [s["ns"] for s in samples]
        require(all(s["status"] == "exact" for s in samples[:7]), "ineligible target")
        fields = dict(q3_1=ns[0], q3_2=ns[1], q3_through2=sum(ns[:2]),
                      q3_through6=sum(ns[:6]), q3_median_3_6=median(ns[2:6]), q1=ns[6])
        if samples[7]["status"] == "exact":
            fields.update(q4=ns[7], all=sum(ns))
        if turn == 0:
            fields.update(q3_open_plus1=opened+ns[0], q3_open_plus6=opened+sum(ns[:6]))
        row.update({prefix+field+"_ns": value for field,value in fields.items()})
    row["q3_total12_ns"] = row["first_q3_through6_ns"] + row["repeat_q3_through6_ns"]
    if "first_all_ns" in row and "repeat_all_ns" in row:
        row.update(all_ns=row["first_all_ns"]+row["repeat_all_ns"],
                   process_ns=end["exit_ns"]-end["start_ns"])
    return row


def effects(result):
    require(result["qualified"], "failed timing gate")
    panels = defaultdict(lambda: defaultdict(dict))
    for s in result["sessions"]:
        j = s["job"]
        key = "-".join([j["suite"],j["api"],j["opening"]])
        panels[key][j["block"]][j["arm"]] = metrics(s)
    require(len(panels) == len(p.APIS)*len(p.DATABASES)*2, "missing panel")
    out = {}
    for key, blocks in panels.items():
        require(len(blocks) == 2 and all(row.keys() == p.ARM.keys() for row in blocks.values()),
                "incomplete crossover")
        common = set.intersection(*(set(r) for b in blocks.values() for r in b.values()))
        ratios = {}
        if "all_ns" not in common:
            common.discard("rss_bytes")
        for a,b in ("SO","OJ","JA","OA","SJ","SA"):
            values = {}
            for field in sorted(common):
                if not all(min(block[a][field],block[b][field]) > 0 for block in blocks.values()):
                    continue
                pairs = [row[a][field] / row[b][field] for row in blocks.values()]
                values[field] = dict(ratios=pairs, gm=geometric_mean(pairs),
                                     losses=[i for i,r in zip(blocks,pairs) if r<1])
            ratios[a+"_over_"+b] = values
        out[key] = dict(blocks=blocks, ratios=ratios)
    return out
