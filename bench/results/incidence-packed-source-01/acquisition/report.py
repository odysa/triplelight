"""Per-frame loss preservation and raw effect ledgers. No latency modeling."""
from collections import Counter, defaultdict

import model as m
from audit import COSTS
from fixture import need


def groups(row):
    n, g = row["n"], row["g"]
    return ("all", "many_labels" if 10*g>=9*n else "few_labels" if 4*g<=n else "mixed",
            "large" if n>=1_000_000 else "smaller")


def logical(row, channel):
    return 8*(row["inverse_words"] + sum(row[k+"_"+channel] for k in "seha"))


def trace(tables, control):
    summary = {}
    losses = []
    for name, rows in tables.items():
        totals = defaultdict(Counter)
        for old, r in zip(control, rows, strict=True):
            need(old["predicate"]==r["predicate"], "frame identity")
            cost = {k:r[k] for k in COSTS if k not in ("scratch_bytes","beta")}
            for chan in ("span","fetches"):
                a,b = logical(old,chan),logical(r,chan)
                cost[chan+"_bytes"]=b
                cost[chan+"_delta"]=b-a
                cost[chan+("_loss" if b>a else "_win" if b<a else "_tie")]=1
                if b>a:
                    losses.append((name,chan,r["predicate"],a,b,b-a))
            for bucket in groups(r):
                dest = totals[bucket]
                dest.update(predicates=1, n=r["n"], g=r["g"], answers=r["answer"],
                            tile_probes=8*(r["fields"]+r["neighbor_words"]))
                dest.update(cost)
                dest["peak_scratch"] = max(dest["peak_scratch"],r["scratch_bytes"])
                dest["peak_with_receipts"] = dest["peak_scratch"]+r["receipt_heap"]
        all_frames = totals["all"]
        all_frames["catalog_bytes"]=rows[0]["catalog_words"]*8
        for chan in ("span","fetches"):
            all_frames[chan+"_with_catalog"]=all_frames[chan+"_bytes"]+all_frames["catalog_bytes"]
        summary[name]=dict(totals)
    if all(k in summary for k in m.BASE):
        effects={}
        for chan in ("span","fetches"):
            g,s,a,j = [summary[k]["all"][chan+"_bytes"] for k in m.BASE]
            effects[chan] = dict(stream_minus_guard=s-g,anchors_minus_guard=a-g,
                                 joint_minus_stream=j-s,joint_minus_anchors=j-a,
                                 interaction_bytes=j-s-a+g,joint_minus_guard=j-g)
        summary["effects"]=effects
    return summary,m.tsv(("arm","measure","predicate","control","observed","added_bytes"),losses)


def quantiles(values):
    ordered = sorted(values)
    return {f"p{k}_ns": ordered[m.ceildiv(k*len(ordered),100)-1] for k in (50,95,99)}


def timing(tables):
    results = {}
    losses = []
    won = 0
    for leg in range(2):
        guard = tables[f"leg{leg}-guard"]
        joint = tables[f"leg{leg}-joint"]
        for i,(g,j) in enumerate(zip(guard,joint,strict=True)):
            name = f"leg{leg}/"+("repeat" if i else "first")
            totals = defaultdict(Counter)
            xs, ys = defaultdict(list),defaultdict(list)
            for a,b in zip(g,j,strict=True):
                before,after = a["ns"],b["ns"]
                need(a["predicate"]==b["predicate"],"pair")
                if after>before:
                    losses.append((leg,i,a["predicate"],before,after,after-before))
                for key in groups(a):
                    t = totals[key]
                    t.update(n=a["n"],predicates=1,guard_ns=before,joint_ns=after,
                             delta_ns=after-before,losses=int(after>before),
                             ties=int(after==before),wins=int(after<before))
                    xs[key].append(before)
                    ys[key].append(after)
            for key,t in totals.items():
                t.update({"guard_"+k:x for k,x in quantiles(xs[key]).items()})
                t.update({"joint_"+k:x for k,x in quantiles(ys[key]).items()})
            p,q = g[0]["pass_ns"], j[0]["pass_ns"]
            all_frames = totals["all"]
            all_frames.update(guard_pass_ns=p,joint_pass_ns=q,delta_pass_ns=q-p,
                              guard_rows_per_s=all_frames["n"]*10**9//p,
                              joint_rows_per_s=all_frames["n"]*10**9//q)
            won += int(q<p and all_frames["delta_ns"]<0)
            results[name] = dict(totals)
    results["pass_and_kernel_wins_of_four"]=won
    return results,m.tsv(("leg","pass","predicate","guard_ns","joint_ns","added_ns"),losses)
