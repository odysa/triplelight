"""Disaggregate selection, staging, and fallback. Preserve all positive deltas."""
from collections import Counter, defaultdict
from itertools import combinations

import model as m
from audit import COSTS
from fixture import need


def groups(row):
    n, g, b = row["n"], row["g"], row["b"]
    heavy = m.heavy(n, g, b)
    tags = ["all", "many_labels" if 10*g >= 9*n else "few_labels" if 4*g <= n else "mixed",
            "large" if n >= 1_000_000 else "smaller",
            "heavy" if heavy else "other",
            "simple_joint" if 4*g > n else "simple_guard"]
    if heavy:
        tags.append("predicate_"+str(row["predicate"]))
    return tags


def logical(row, channel):
    return 8*(row["inverse_words"]+sum(row[k+"_"+channel] for k in "seha"))


def costs(row):
    scratch = row["scratch_bytes"]
    fetched = logical(row, "fetches")
    stage = row["stage_bytes"]+4*(row["stage_reads"]+row["stage_writes"])
    return dict(span=logical(row, "span"), fetches=fetched, scratch=scratch,
                source_plus_stage=fetched+stage)


def trace(tables, control):
    summary = {}
    losses = []
    for name, rows in tables.items():
        totals = defaultdict(Counter)
        for old, cur in zip(control, rows, strict=True):
            p = cur["predicate"]
            need(p == old["predicate"], "trace frame")
            cost = Counter({k: cur[k] for k in COSTS
                            if k not in ("scratch_bytes", "beta", "stage_width")})
            a, z = costs(old), costs(cur)
            for chan in z:
                cost[chan+"_bytes"] = z[chan]
                cost[chan+"_delta"] = z[chan]-a[chan]
                flag = "_loss" if z[chan]>a[chan] else "_win" if z[chan]<a[chan] else "_tie"
                cost[chan+flag] = 1
                if z[chan] > a[chan]:
                    losses.append((name, chan, p, a[chan], z[chan], z[chan]-a[chan]))
            cost.update(predicates=1, n=cur["n"], g=cur["g"], answers=cur["answer"],
                        staged=int(cur["stage_width"] > 0),
                        tile_probes=8*(cur["fields"]+cur["neighbor_words"]))
            for bucket in groups(cur):
                dest = totals[bucket]
                dest.update(cost)
                dest["peak_scratch"] = max(dest["peak_scratch"], cur["scratch_bytes"])
                dest["peak_stage"] = max(dest["peak_stage"], cur["stage_bytes"])
                dest["peak_with_receipts"] = dest["peak_scratch"]+cur["receipt_heap"]
        all_frames = totals["all"]
        all_frames["catalog_bytes"] = rows[0]["catalog_words"]*8
        for chan in ("span", "fetches", "source_plus_stage"):
            all_frames[chan+"_with_catalog"] = all_frames[chan+"_bytes"]+all_frames["catalog_bytes"]
        summary[name] = dict(totals)
    effects = {}
    for chan in ("span", "fetches", "source_plus_stage"):
        effects[chan] = {}
        for x, y in combinations(m.ROUTES, 2):
            a, b = (summary[k]["all"][chan+"_bytes"] for k in (x,y))
            effects[chan][y+"_minus_"+x] = b-a
    summary["effects"] = effects
    return summary, m.tsv(("arm", "measure", "predicate", "guard", "observed", "added_bytes"), losses)


def quantiles(values):
    ordered = sorted(values)
    return {f"p{k}_ns": ordered[m.ceildiv(k*len(ordered),100)-1] for k in (50,95,99)}


def position(base, candidate, pair, leg, index, losses):
    totals = defaultdict(Counter)
    samples = defaultdict(lambda: ([], [], []))
    worst = []
    for a, b in zip(base, candidate, strict=True):
        x, y, p = a["ns"], b["ns"], a["predicate"]
        need(p == b["predicate"], "timed frame")
        delta = y-x
        if delta > 0:
            losses.append((pair, leg, index, p, x, y, delta))
            worst.append((delta, p, x, y, a["n"], a["g"], a["b"]))
        for key in groups(a):
            totals[key].update(n=a["n"], predicates=1, baseline_ns=x, candidate_ns=y,
                               delta_ns=delta, losses=int(delta>0), ties=int(delta==0),
                               wins=int(delta<0), added_ns=max(0,delta), saved_ns=max(0,-delta))
            for values, value in zip(samples[key], (x,y,delta), strict=True):
                values.append(value)
    for key, tab in totals.items():
        for label, values in zip(("baseline","candidate","delta"), samples[key], strict=True):
            tab.update({label+"_"+k:v for k,v in quantiles(values).items()})
        need(tab["delta_ns"] == tab["added_ns"]-tab["saved_ns"], "loss calculation")
    old, new = base[0]["pass_ns"], candidate[0]["pass_ns"]
    total = totals["all"]
    total.update(baseline_pass_ns=old, candidate_pass_ns=new, delta_pass_ns=new-old,
                 baseline_rows_per_s=total["n"]*10**9//old,
                 candidate_rows_per_s=total["n"]*10**9//new)
    out = dict(totals)
    out["largest_losses"] = [dict(added_ns=d, predicate=p, baseline_ns=x, candidate_ns=y,
                                  n=n, g=g, b=b) for d,p,x,y,n,g,b in sorted(worst, reverse=True)[:12]]
    return out


def timing(stage, tables):
    summary, losses = {}, []
    for pair, (base, candidate) in enumerate(combinations(m.TIMING[stage], 2)):
        report = dict(pair=pair, baseline=base, candidate=candidate)
        primary = kernel = wall = 0
        for leg in (0,1):
            a, b = (tables[f"leg{leg}-{k}"] for k in (base,candidate))
            for index, (x,y) in enumerate(zip(a,b,strict=True)):
                label = f"leg{leg}/"+("repeat" if index else "first")
                data = position(x, y, pair, leg, index, losses)
                report[label] = data
                k = data["all"]["delta_ns"] < 0
                p = data["all"]["delta_pass_ns"] < 0
                kernel += k
                wall += p
                primary += k and p
        report.update(pass_and_kernel_wins_of_four=primary, kernel_wins=kernel, pass_wins=wall)
        summary[candidate+"_vs_"+base] = report
    return summary, m.tsv(("pair","leg","pass","predicate","baseline_ns","candidate_ns","added_ns"), losses)
