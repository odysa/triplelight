"""Offline evidence replay. A failed comparison never becomes a zero-duration sample."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import math
import os
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import protocol as p
import register
import tables


def nearest(sample, percent):
    return sorted(sample)[(len(sample)*percent+99)//100-1]


def rates(rows, field):
    sample = [row[field] for row in rows]
    p.need(sample and all(x > 0 for x in sample), "invalid positive duration")
    return dict(n=len(sample), p50_ns=nearest(sample, 50), p95_ns=nearest(sample, 95),
                p99_ns=nearest(sample, 99), sum_ns=sum(sample), sequential_qps=len(sample)*1e9/sum(sample))


def describe(rows, procs):
    phases = {"all":rows, "first":[r for r in rows if not r["call"]],
              "repeat":[r for r in rows if r["call"]]}
    latency = {key:{field:rates(part, column) for field, column in (("api","ns"),("wall","wall_ns"))}
               for key, part in phases.items() if part}
    return dict(latency=latency, worker_lifetime_qps=len(rows)*1e9/sum(x["elapsed_ns"] for x in procs),
                peak_rss_bytes=max(x["rss"] for x in procs), median_rss_bytes=median(x["rss"] for x in procs),
                scratch_sampled_peak_bytes=max(x["sampled_bytes"] for x in procs),
                startup_ns=median(x["ready_ns"] for x in procs))


def paired(candidate, control, blocks):
    parts = []
    for b in range(blocks):
        a = [x for x in candidate if x["block"] == b]
        c = [x for x in control if x["block"] == b]
        p.need(len(a) == len(c) > 0, "unpaired block")
        row = dict(block=b, candidate_first=a[0]["position"] < c[0]["position"])
        for label, field in (("api","ns"), ("wall","wall_ns")):
            row[label] = sum(x[field] for x in a)/sum(x[field] for x in c)
        parts.append(row)
    result = {}
    for label in ("api", "wall"):
        q = [x[label] for x in parts]
        result[label] = dict(median=median(q), best=min(q), worst=max(q), losses=sum(x>1 for x in q),
                             p50=nearest(q,50),p95=nearest(q,95),p99=nearest(q,99),
                             geometric_mean=math.exp(math.fsum(map(math.log,q))/len(q)))
    return dict(parts=parts, **result)


def across_apis(reg, calls):
    """Record divergent pages explicitly. Paired estimates stay within each API."""
    indexed = {(r["mode"],r["arm"],r["case"],r["block"],r["call"]):r for r in calls}
    out = {}
    for a,b in combinations(reg["modes"],2):
        for (m, arm, case, block, num), left in indexed.items():
            if m != a:
                continue
            right = indexed[b, arm, case, block, num]
            entry = out.setdefault((a,b,case,arm),dict(api1=a,api2=b,case=case,arm=arm,
                planned=0,comparable=0,changed_order=0,changed_bag=0,examples=[]))
            entry["planned"] += 1
            if left["valid"] and right["valid"]:
                entry["comparable"] += 1
                entry["changed_bag"] += left["bag"] != right["bag"]
                entry["changed_order"] += left["order"] != right["order"]
                if left["order"] != right["order"] and len(entry["examples"]) < 3:
                    entry["examples"].append([left["slot"],right["slot"],num])
    return [out[k] for k in sorted(out)]


def summarize(reg, diagnosis, timing):
    gates = evidence.gates(reg, diagnosis["facts"])
    sets = [diagnosis] + ([timing] if timing else [])
    trusted = all(s["valid"] for s in sets)
    if timing:
        trusted &= diagnosis["close"]["tick"] <= timing["begin"]["tick"]
    groups, workers = defaultdict(list), defaultdict(list)
    calls, processes = [], []
    for data in sets:
        for slot, proc in data["procs"].items():
            rows = data["facts"][slot]["details"]
            calls.extend(rows)
            processes.append(proc)
            if proc["block"] < 0:
                continue
            key = evidence.cell(proc)
            gate = gates[key]
            if proc["arm"] not in gate["allowed"]:
                p.need("blocked" in proc, "unauthorized timing after failed diagnostics")
            if proc.get("blocked", "").startswith("diagnostic gate "):
                p.need(proc["arm"] not in gate["allowed"] and proc["blocked"]=="diagnostic gate "+gate["reason"],
                       "wrong diagnostic gate")
            for x in rows:
                x["same_order"] = x.get("order") is not None and x["order"] == gate["order"]
                x["same_bag"] = x.get("bag") is not None and x["bag"] == gate["bag"]
            groups[key, proc["arm"]].extend(rows)
            workers[key, proc["arm"]].append(proc)
    panels, contrasts = [], []
    for key, gate in sorted(gates.items()):
        mode, case = key
        valid = trusted and timing is not None and bool(gate["allowed"])
        summary = []
        for arm in p.ARMS:
            rows, procs = groups[key,arm], workers[key,arm]
            if arm in gate["allowed"]:
                valid &= len(procs) == reg["blocks"] and len(rows) == reg["blocks"]*reg["calls"]
                valid &= all(not x.get("blocked") and not x.get("errors") for x in procs)
                valid &= all(x["valid"] and x["same_order"] and x["same_bag"] and "error" not in x for x in rows)
            summary.append(dict(arm=arm, workers=len(procs), issued=sum(x["status"] != "unissued" for x in rows),
                                planned=len(rows), valid=sum(x["valid"] for x in rows),
                                statuses=dict(Counter(x["status"] for x in rows)),
                                changed_order=sum(x["valid"] and not x["same_order"] for x in rows),
                                changed_bag=sum(x["valid"] and not x["same_bag"] for x in rows)))
        panels.append(dict(mode=mode, case=case, diagnostic=gate, credited=bool(valid), arms=summary))
        if not valid:
            continue
        for row in summary:
            if row["arm"] in gate["allowed"]:
                row.update(describe(groups[key,row["arm"]], workers[key,row["arm"]]))
        if not gate["matched"]:
            continue
        for control,candidate in combinations(gate["allowed"],2):
            contrasts.append(dict(mode=mode, case=case, candidate=candidate, control=control,
                full_gate=gate["matched"],**paired(groups[key,candidate], groups[key,control],reg["blocks"])))
    ok = trusted and all(panel["diagnostic"]["matched"] and
                         (timing is None or panel["credited"]) for panel in panels)
    info = dict(complete=ok, trusted=trusted, sessions=[s["close"] for s in sets], cases=len(gates),
                matched=sum(x["credited"] and x["diagnostic"]["matched"] for x in panels),
                partial=sum(x["credited"] and not x["diagnostic"]["matched"] and
                            len(x["diagnostic"]["allowed"])>1 for x in panels),
                standalone=sum(x["credited"] and len(x["diagnostic"]["allowed"])==1 for x in panels),
                excluded=sum(not x["credited"] for x in panels),
                blocked=sum("blocked" in x for x in processes),
                bad_calls=sum(not x["valid"] for x in calls),
                contrasts=len(contrasts),
                calls=len(calls), statuses=dict(Counter(x["status"] for x in calls)), processes=len(processes))
    return info, panels, contrasts, calls, processes


def report(a):
    root = a.root.resolve(strict=True)
    reg = p.read(root/"plan.json", a.pin)
    register.verify(reg)
    check = p.checker(a.oracle, reg["oracle"], reg["cases"])
    diagnosis = evidence.replay(root, reg, "diagnose", a.pin, a.diagnostic, check)
    timing = evidence.replay(root, reg, "time", a.pin, a.timed, check, a.diagnostic) if a.timed else None
    info, panels, contrasts, calls, processes = summarize(reg, diagnosis, timing)
    info.update(plan_sha=a.pin, diagnostic_sha=a.diagnostic, timed_sha=a.timed)
    out = a.out.resolve()
    p.need(not out.is_relative_to(root) and not out.is_relative_to(p.HERE), "disjoint report path")
    out.mkdir()
    p.save(out/"qa.json", info)
    p.save(out/"summary.json", panels)
    p.save(out/"witnesses.json",diagnosis["joint"])
    p.save(out/"paired.json", contrasts)
    p.save(out/"api-check.json", across_apis(reg, calls))
    for name, data in (("calls",calls), ("processes",processes)):
        with (out/(name+".jsonl")).open("xb") as f:
            for item in data:
                f.write(p.wire(item))
    tables.render(out,panels,contrasts,calls)
    records = "".join(f"{p.sha(x)}  {x.name}\n" for x in sorted(out.iterdir()))
    with (out/"SHA256SUMS").open("xb") as f:
        f.write(records.encode())
    print("audit_sha="+p.sha(out/"SHA256SUMS"))
    print(f'complete={info["complete"]} trusted={info["trusted"]} cells={info["cases"]} '
          f'matched={info["matched"]} partial={info["partial"]} standalone={info["standalone"]} '
          f'excluded={info["excluded"]} calls={info["calls"]}')
    for entry in panels:
        if not entry["diagnostic"]["matched"] or (timing and not entry["credited"]):
            print(entry["mode"], entry["case"], entry["diagnostic"]["reason"] or "failed timed gate")
    if not info["complete"]:
        raise SystemExit(2)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--pin", required=True)
    cli.add_argument("--diagnostic", required=True)
    cli.add_argument("--timed")
    cli.add_argument("--oracle", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    report(cli.parse_args())
