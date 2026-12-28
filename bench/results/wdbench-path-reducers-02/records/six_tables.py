"""Descriptive tables for the fixed positions. Numeric contrasts require a complete study."""
from collections import Counter
from itertools import product
import json

from six_design import require, validate
from six_metrics import (ARMS, CASES, GROUPS, MODES, OPS, PASSES, contrasts, counts,
                         pairs, sensitivity, summary, usable)


def tsv(header, rows):
    columns = header.split()
    output = ["\t".join(columns)]
    for row in rows:
        require(len(row) == len(columns), "table width")
        output.append("\t".join("-" if x is None else str(x) for x in row))
    return ("\n".join(output)+"\n").encode("ascii")


def compact(x):
    return (json.dumps(x, indent=2, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def f(x):
    return f"{x:.6f}"


def role(case):
    return "target" if case in OPS else "control"


def inventory(packet):
    rows = packet["calls"]
    result = counts(rows)
    result["phase_status"] = packet["status"]
    result["stage"] = packet["stage"]
    result["reason"] = packet["reason"]
    result["accepted"] = packet["accepted"]
    result["unissued"] = len(rows)-result["issued"]
    result["session_outcomes"] = dict(Counter(s["status"] for s in packet["sessions"]))
    result["zero_native_clocks"] = sum(q["native_ns"] == 0 for q in rows)
    return result


def detail(packet):
    calls = packet["calls"]
    sets, gaps, observations = [], [], []
    for mode, cache, arm, case in product(MODES, PASSES["timing"], ARMS, CASES):
        group = [q for q in calls if (q["mode"],q["cache"],q["arm"],q["case"]) == (mode,cache,arm,case)]
        require(len(group) == 6, "six blocks per case")
        n = counts(group)
        supported = sum(usable(q, packet["sessions"]) for q in group)
        sets.append([mode, cache, arm, case, role(case), 6, n["issued"], n["complete_bodies"],
                     n["observed_matches"], supported, sum(q["session_healthy"] for q in group)])
        if packet["accepted"]:
            native = sorted(q["native_ns"] for q in group)
            observations.append([mode,cache,arm,case,role(case),len(group),sum(native),native[0],
                                 native[2],native[-1],sum(q["cpu_us"] for q in group)])
        for q in group:
            if not (q["verified"] and q["session_healthy"] and q["native_ns"]):
                gaps.append([mode,cache,arm,case,q["block"],q["slot"],q["ordinal"],q["status"],
                             q["reference"],q["historical"],q["session_healthy"],q["native_ns"] == 0])
    records = {
        "tables/denominators.tsv": tsv("mode pass arm case role assigned issued typed matched supported healthy", sets),
        "tables/exceptions.tsv": tsv("mode pass arm case block slot ordinal status reference history healthy zero_ns", gaps),
    }
    if packet["accepted"]:
        records["tables/cases.tsv"] = tsv(
            "mode pass arm case role matched sum_ns min_ns p50_ns max_ns cpu_us", observations)
    return records


def slower(rows):
    return [p for p in rows if p["candidate_minus_control_ns"] > 0]


def statistics(packet):
    sessions, calls = packet["sessions"], packet["calls"]
    require(packet["accepted"], "no estimates on a withheld panel")
    values = list(pairs(sessions, calls))
    effects = list(contrasts(values, True))
    carry = list(sensitivity(sessions, effects))
    require((len(values),len(effects),len(carry)) == (1728,576,48), "complete comparisons")
    require(all(p["paired"] for p in values), "pair eligibility")
    return dict(summary=summary(sessions,calls,"timing"), pairs=values, contrasts=effects, carry=carry)


def rates(data):
    windows = data["summary"]["windows"]
    passes = data["summary"]["pass_rates"]
    return {
        "tables/latency.tsv": tsv(
            "mode arm pass assigned matches support p50_ns p95_ns p99_ns sum_ns cpu_us",
            [[x["mode"],x["arm"],x["cache"],x["assigned"],x["observed_matches"],x["clock_support"],
              x["p50_ns"],x["p95_ns"],x["p99_ns"],x["successful_native_ns"],x["successful_cpu_us"]]
             for x in passes]),
        "tables/throughput.tsv": tsv(
            "mode arm sessions assigned matches inner_ns outer_ns inner_verified_qps outer_verified_qps peak_bytes",
            [[x["mode"],x["arm"],x["sessions"],x["assigned"],x["observed_matches"],x["inner_ns"],x["outer_ns"],
              f(x["inner_verified_qps"]),f(x["outer_verified_qps"]),x["peak_bytes"]] for x in windows]),
    }


def pair_tables(data):
    records, losses = [], []
    for row in slower(data["pairs"]):
        losses.append([row["mode"],row["cache"],row["control"],row["candidate"],
                       row["case"],role(row["case"]),row["block"],row["control_ns"],row["candidate_ns"],
                       row["candidate_minus_control_ns"],int(row["slower_1_5"])])
    for x in data["contrasts"]:
        records.append([x["mode"],x["cache"],x["control"],x["candidate"],x["scope"],
                        role(x["scope"]) if x["scope"] in CASES else "subset",
                        x["assigned_pairs"],x["complete_pairs"],x["faster"],x["slower"],
                        x["wins"],x["ties"],x["losses"],f(x["geomean"]),f(x["median"]),
                        f(x["minimum"]),f(x["maximum"]),f(min(x["omit"])),f(max(x["omit"])),
                        f(x["control_earlier"]),f(x["candidate_earlier"])])
    return {
        "tables/contrasts.tsv": tsv(
            "mode pass baseline candidate scope role assigned paired faster_gt_1_5 slower_gt_1_5 "
            "wins ties losses geomean median min max omit_min omit_max baseline_first candidate_first",records),
        "tables/regressions.tsv": tsv(
            "mode pass baseline candidate case role block baseline_ns candidate_ns delta_ns slower_gt_1_5",losses),
    }


def findings(data):
    ordered = list(product(MODES,PASSES["timing"]))
    lookup = {(x["control"],x["candidate"],x["scope"],x["mode"],x["cache"]):x
              for x in data["contrasts"]}
    out = [
        "## Main divided by all",
        "",
        "The targets are the three requests selected for historically high cost. "
        "The controls are three prespecified shorter requests. A ratio above one favors all. "
        "The omission interval drops each of six blocks once.",
        "",
        "| API | Pass | Target ratio | Target omission | Target blocks won | Control ratio | Control omission | Controls slower | Over 1.5× slower |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    def omission(x):
        return f(min(x["omit"]))+"–"+f(max(x["omit"]))
    for m,t in ordered:
        g = lookup["main","all","targets",m,t]
        c = lookup["main","all","controls",m,t]
        panel = [p for p in data["pairs"] if p["case"] in GROUPS["controls"]
                 and (p["control"],p["candidate"],p["mode"],p["cache"]) == ("main","all",m,t)]
        require(len(panel) == 18, "control denominator")
        out.append(f"| {m} | {t} | {f(g['geomean'])} | {omission(g)} | {g['wins']}/6 | "
                   f"{f(c['geomean'])} | {omission(c)} | {len(slower(panel))}/18 | {c['slower']}/18 |")
    out.extend(["", "## Each control under main versus all", "",
                "Each row covers six matched block pairs. The last column gives the largest signed increase in "
                "nanoseconds. A negative maximum means every pair got faster.", "",
                "| API | Pass | Control | Ratio | Slower | Over 1.5× slower | Largest change (ns) |",
                "| --- | --- | --- | ---: | ---: | ---: | ---: |"])
    for (m,t),case in product(ordered,GROUPS["controls"]):
        c = lookup["main","all",case,m,t]
        values = [b["candidate_ns"]-b["control_ns"] for b in c["blocks"]]
        out.append(f"| {m} | {t} | {case} | {f(c['geomean'])} | {c['losses']}/6 | "
                   f"{c['slower']}/6 | {max(values):+d} |")
    out.extend(["", "## Within-trial and build comparisons", "",
                "Single-operator columns compare unset against that setting on its designated target. "
                "The other columns use the named three-case subset.", "",
                "| API | Pass | Chain | Power | Group | Main/unset targets | Unset/all targets | Unset/all controls |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for m,t in ordered:
        keys = [("unset",op,case) for case,op in OPS.items()]
        keys.extend([("main","unset","targets"),("unset","all","targets"),("unset","all","controls")])
        ratios = [f(lookup[a,b,c,m,t]["geomean"]) for a,b,c in keys]
        out.append("| "+" | ".join([m,t,*ratios])+" |")
    losses = slower(data["pairs"])
    severe = sum(p["slower_1_5"] for p in losses)
    out.extend(["", f"Across the 1,728 paired comparisons, {len(losses):,} were slower, "
                f"including {severe:,} over 1.5× slower. These comparisons reuse observations. "
                "The regression table retains every loss on targets and controls, including all nonprimary arm pairs."])
    return out


def outputs(diagnostic, timing):
    validate("diagnostic",diagnostic)
    validate("timing",timing)
    status = {k:inventory(packet) for k,packet in (("diagnostic",diagnostic),("timing",timing))}
    status["diagnostic"]["admissions"] = sum(len(x["admitted"]) for x in diagnostic["activation"])
    tables = detail(timing)
    tables["summary.json"] = compact(status)
    t = status["timing"]
    outcome = "Accepted" if timing["accepted"] else "Withheld"
    text = ["# Merged path-reduction study", "",
            "**"+outcome+".** The diagnostic had 72 matches in 72 assignments, with all 12 required admissions. "
            f"The timed ledger contains {t['observed_matches']} observed matches, {t['complete_bodies']} typed "
            f"results and {t['unissued']} unissued positions among 864 assignments.", ""]
    if timing["accepted"]:
        data = statistics(timing)
        tables.update(rates(data))
        tables.update(pair_tables(data))
        text.extend(findings(data))
    else:
        if t["reason"] is not None:
            text.extend([f"Phase stopped during **{t['stage']}** with reason **{t['reason']}**.", ""])
        text.append("The timing gate withheld comparative estimates. Retain every exception and missing position. "
                    "No ratio, rate, loss tally or latency distribution is qualified for this phase.")
    tables["RESULTS.md"] = ("\n".join(text)+"\n").encode()
    return tables
