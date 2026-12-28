"""Recheck raw calls and reject any incomplete run before exporting replay tables."""
import gzip
import io
import json
import math
import re
import sys

import design as d
sys.path.insert(0, str(d.GENERATOR))
import make

REVIEW = "sample ordinal key status rows query_ns drop_ns sha256"
CALLS = {"first": "session pass ordinal query status rows query_ns drop_ns",
         "spelling": "api block arm pass case ns"}
SESSIONS = "session block api position arm exit assigned wall_ns peak_bytes user_s system_s"
FIXED = "rows sources targets pairs events seeks edges rounds peak_bytes".split()
LAUNCHER = ("session real_s user_s system_s rss_bytes avg_shared avg_data avg_stack "
            "page_reclaims page_faults swaps block_input block_output messages_sent "
            "messages_received signals voluntary_switches involuntary_switches "
            "instructions cycles peak_footprint_bytes")


def tsv(fields):
    return "\t".join(map(str, fields))


def observation(node, api, mode, keys, answers, diagnose):
    meta = d.read(node / "observed.json")
    trace = node / "trace.log"
    traced = diagnose and mode != "N"
    d.need(meta["api"] == api and meta["mode"] == mode and meta["errors"] == []
           and meta["n"] == 2 * len(keys) and meta["wall_ns"] > 0, "failed session")
    d.need(trace.exists() == traced and not trace.is_symlink()
           and meta["trace"] == (trace.stat().st_size if traced else None), "trace mode")
    d.need((node / "schedule").read_bytes() == d.lines(keys), "wrong query order")
    files = node / "answers"
    d.need({p.name for p in files.iterdir()} ==
           {f"{i}-{s}.json" for i in range(len(keys)) for s in range(2)}, "answer inventory")
    records = (node / "review.tsv").read_text(encoding="ascii").splitlines()
    d.need(len(records) == 1 + meta["n"] and records[0] == tsv(REVIEW.split()), "review schema")
    clocks = node / "rows"
    d.need(clocks.exists() == (api == "ids"), "worker clock source")
    native = clocks.read_text(encoding="ascii").splitlines() if api == "ids" else []
    d.need(not clocks.exists() or len(native) == meta["n"], "native count")
    calls = []
    for j, record in enumerate(records[1:]):
        s, i = divmod(j, len(keys))
        key = keys[i]
        a, b, query, status, rows, ns, drop, receipt = record.split("\t")
        d.need((a, b, query, status) == (str(s), str(i), key, "ok"), "failed or reordered call")
        n, t, dt = map(int, (rows, ns, drop))
        path = files / f"{i}-{s}.json"
        d.need(t > 0 and dt >= 0 and d.sha(path) == receipt and
               make.check(path.read_bytes(), answers[key]) == n, "answer or clock mismatch")
        if api == "ids":
            d.need(list(map(int, native[j].split())) == [i, s, n, t, dt], "native disagreement")
        else:
            d.need(dt == 0, "unexpected HTTP drop clock")
        calls.append((s, i, key, status, n, t, dt))
    return meta["wall_ns"], calls


def trace_record(info, mode, key, record):
    d.need(record["eligible"] and not record["fallback"] and
           record["strategy"] == d.MODES[mode] and record["inverse"] == (key[0] in "wiz")
           and record["plus"] and record["predicate_known"], "wrong path dispatch")
    fixed = {c: record[c] for c in FIXED}
    d.need(all(type(n) is int and n >= 0 for n in fixed.values()), "invalid counters")
    d.need(fixed == info.setdefault(mode + "-" + key, fixed), "unstable work counts")


def diagnostics(work, study, answers):
    keys, info = sorted(answers), {}
    for api in d.APIS:
        for mode in d.ARMS[study]:
            node = work / "diagnostics" / study / (api + "-" + mode)
            observation(node, api, mode, keys, answers, True)
            if mode != "N":
                rows = (node / "trace.log").read_bytes().splitlines()
                for key, row in zip(keys * 2, rows, strict=True):
                    trace_record(info, mode, key, json.loads(row))
    d.need(d.digest(d.encoded(info)) == d.pins()["diagnostics"][study], "diagnostic mismatch")
    return info


def diagnostic_table(info):
    return d.lines([tsv(["arm", "query", *FIXED])] +
                   [tsv([k[0], k[2:], *(info[k][f] for f in FIXED)]) for k in sorted(info)])


def launcher(j, lines):
    # The recorded Darwin profile uses the three times and 17 ordered counters of time -l.
    fields = re.fullmatch(r"\s*([0-9.]+)\s+real\s+([0-9.]+)\s+user\s+([0-9.]+)\s+sys\s*", lines[0])
    d.need(fields is not None and len(lines) == 18, "unexpected launcher format")
    times = fields.groups()
    counters = [int(row.split()[0]) for row in lines[1:]]
    d.need(all(math.isfinite(float(x)) and float(x) >= 0 for x in times) and min(counters) >= 0,
           "invalid launcher values")
    return tsv([j, *times, *counters])


def calls_table(study, j, api, block, arm, calls):
    for s, i, key, status, n, t, dt in calls:
        if study == "first":
            yield tsv([j, s, i, key, status, n, t, dt])
        else:
            yield tsv([api, block, arm, s, key, t])


def compress(raw):
    output = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0, compresslevel=9) as z:
        z.write(raw)
    return output.getvalue()


def export(work, study, answers, info, output):
    source = work / "measured" / study
    jobs = list(d.sessions(study))
    d.need((source / "completed").read_bytes() == d.lines(label + " 0" for label, *_ in jobs),
           "missing, reordered or failed job")
    before, after = (d.read(source / f) for f in ("before.json", "after.json"))
    d.need(before == after and before["workers"] == d.read(work / "workers.json"),
           "host or worker changed")
    calls = [tsv(CALLS[study].split())]
    sessions = [tsv(SESSIONS.split())]
    launch = [tsv(LAUNCHER.split())]
    for j, (label, block, api, pos, arm) in enumerate(jobs):
        node = source / label
        wall, results = observation(node, api, arm, d.order(study, block, answers), answers, False)
        usage = d.read(node / "usage.json")
        d.need(pos == usage["position"] and usage["peak"] > 0 and
               all(math.isfinite(usage[k]) and usage[k] >= 0 for k in ("user", "system")),
               "bad usage")
        sessions.append(tsv([j, block, api, pos, arm, 0, len(results), wall, usage["peak"],
                             usage["user"], usage["system"]]))
        calls.extend(calls_table(study, j, api, block, arm, results))
        if not before["portable"]:
            log = (source / (label + ".log")).read_text(encoding="ascii").splitlines()
            launch.append(launcher(j, log))
    d.need(len(calls) - 1 == {"first": 30336, "spelling": 121344}[study], "wrong denominator")
    output.mkdir()
    (output / "diagnostics.tsv").write_bytes(diagnostic_table(info))
    (output / "sessions.tsv").write_bytes(d.lines(sessions))
    if study == "first":
        (output / "calls.tsv.gz").write_bytes(compress(d.lines(calls)))
    else:
        (output / "calls.tsv").write_bytes(d.lines(calls))
    if not before["portable"]:
        (output / "launcher.tsv").write_bytes(d.lines(launch))
    d.save(output / "profile.json", {k: v for k, v in before.items() if k != "boot"})
    print(study, len(jobs), "complete sessions,", len(calls) - 1, "verified calls")
