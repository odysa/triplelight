"""Replay the sealed WDBench path trial from redacted records. Standard library only."""
import argparse
from collections import Counter
from itertools import combinations, product
import json
from math import prod
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
from checks import API, ARMS, BUDGET, HERE, REPORTS, ROWS, require
import render

PAIRS = [a+"/"+b for b, a in combinations(ARMS, 2)]
CLOCKS = ("native_ns", "wall_ns")


def contrast(case, a, b):
    """Keep both outcomes of every scheduled pair, including two failures."""
    require(len(a) == len(b) == 4, "four complete blocks required")
    counts = Counter((x["status"] == "match", y["status"] == "match")
                     for x, y in zip(a, b, strict=True))
    z = dict(both=counts[True, True], numerator_only=counts[True, False],
             denominator_only=counts[False, True], neither=counts[False, False])
    if case == "T":
        z["withheld"] = "completion_only_target"
    elif z["both"] != 4:
        z["withheld"] = "incomplete_matches"
    else:
        for key in CLOCKS:
            x, y = ([r[key] for r in arm] for arm in (a, b))
            z[key] = dict(numerator=x, denominator=y, ratios=[u/v for u, v in zip(x, y)],
                          geometric_ratio=(prod(x)/prod(y))**0.25,
                          slower=sum(u > v for u, v in zip(x, y)),
                          ties=sum(u == v for u, v in zip(x, y)))
    return z


def control_clocks(rows):
    """Clock-only rates on four correct requests, with no estimates for failed arms."""
    if sum(row["status"] == "match" for row in rows) != 4:
        return None
    result = {}
    for key in CLOCKS:
        times = [r[key] for r in rows]
        result[key] = dict(blocks=times, p50=sorted(times)[1], service_qps=4e9/sum(times))
    return result


def cells(calls):
    by = {(r["case"], r["api"], r["sample"], r["arm"], r["block"]): r for r in calls}
    for q, api, phase in product(ROWS, API, ("cold", "repeat")):
        arms = {a: [by[q, api, phase, a, b] for b in range(1, 5)] for a in ARMS}
        outcomes = {a: [r["status"] for r in arm] for a, arm in arms.items()}
        pairs = {p: contrast(q, arms[p[0]], arms[p[-1]]) for p in PAIRS}
        cell = dict(case=q, api=api, sample=phase, outcomes=outcomes, pairs=pairs)
        if q != "T":
            cell["control_clocks"] = {a: control_clocks(arm) for a, arm in arms.items()}
        yield cell


def losses(grid, pair, key):
    rows = [(c["case"], c["api"], c["sample"], c["pairs"][pair][key])
            for c in grid if key in c["pairs"][pair]]
    worst_cell = max((z["geometric_ratio"], q, api, phase) for q, api, phase, z in rows)
    worst_call = max((r, q, api, phase, i) for q, api, phase, z in rows
                     for i, r in enumerate(z["ratios"], 1))
    return dict(eligible=len(rows), slower_cells=sum(z["geometric_ratio"] > 1 for *_, z in rows),
                slower_blocks=sum(z["slower"] for *_, z in rows),
                worst_cell=worst_cell, worst_block=worst_call)


def traced(table):
    jobs = {(j["phase"], j["unit"]): j for j in checks.schedule()}
    for t in table["traces"]:
        charge = 8*t["candidates"]
        subtotal = t["scc_bytes"] + charge
        yield dict(jobs[t["phase"], t["unit"]], **t, candidate_bytes=charge,
                   subtotal_bytes=subtotal, budget_fraction=subtotal/BUDGET)


def summarize(table):
    checks.validate(table)
    checks.registered(table["calls"])
    timed = [r for r in table["calls"] if r["phase"] == "timed"]
    grid = list(cells(timed))
    aggregate = {}
    for group in ("target", "controls"):
        aggregate[group] = {
            a: dict(Counter(r["status"] for r in timed if r["arm"] == a
                            and (r["case"] == "T") == (group == "target"))) for a in ARMS
        }
    phases = {}
    for phase in REPORTS:
        report = table["reports"][phase]
        accepted = report["outcomes"] == {"match": report["assigned"]}
        phases[phase] = {k: report[k] for k in ("assigned", "services", "outcomes", "target_trace")}
        phases[phase]["expected_audit_exit"] = 0 if accepted else 3
    memory = [dict(case=j["case"], api=j["api"], arm=j["arm"], block=j["block"],
                   worker_peak_bytes=1024*w["peak_rss_kib"], group_peak_bytes=w["cgroup_peak_bytes"])
              for j, w in zip(checks.schedule(), table["workers"], strict=True) if j["phase"] == "timed"]
    events = list(traced(table))
    savings = {}
    for api in API:
        p, c = [next(t for t in events if t["phase"] == "diagnostic" and t["api"] == api
                     and t["arm"] == a) for a in "PC"]
        require(p["candidates"] == c["candidates"], "unmatched scratch domains")
        savings[api] = dict(bytes=p["scc_bytes"]-c["scc_bytes"],
                            added_edge_seeks=c["edge_seeks"]-p["edge_seeks"])
    slow = {p: {k: losses(grid, p, k) for k in CLOCKS} for p in PAIRS}
    return dict(schema="path-union-wd-01", phases=phases, cells=grid, timed_assignments=aggregate,
                target_traces=events, savings=savings, timed_process_peaks=memory, controls=slow)


def outputs(result):
    return {"RESULTS.md": render.markdown(result).encode("utf-8"),
            "completion.svg": render.chart(result).encode("utf-8")}


def replay(source=None):
    checks.manifest()
    if source is not None:
        checks.source(Path(source))
    result = summarize(checks.read())
    for name, payload in outputs(result).items():
        require((HERE/name).read_bytes() == payload, "replay mismatch in "+name)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, help="compare public cardinalities and the aggregate bag commitment")
    kind = ap.add_mutually_exclusive_group()
    kind.add_argument("--json", action="store_true", help="write recomputed statistics to stdout")
    kind.add_argument("--out", type=Path, help="new directory for the report, figure and statistics")
    args = ap.parse_args()
    result = replay(args.source)
    payload = (json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()
    if args.out:
        args.out.mkdir()
        for name, data in outputs(result).items():
            (args.out/name).write_bytes(data)
        (args.out/"summary.json").write_bytes(payload)
    if args.json:
        sys.stdout.buffer.write(payload)
    else:
        for phase, r in result["phases"].items():
            print(phase, f'{r["outcomes"]["match"]}/{r["assigned"]} typed matches', r["outcomes"])
        print("Replayed 290 calls, 162 workers and 6 traces. Public tables and figure agree.")


if __name__ == "__main__":
    main()
