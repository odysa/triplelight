"""Editorial summary for the two closed registrations. The same source tables drive the figure."""

import csv
import json
from fractions import Fraction

import protocol as p
import tables

SEALS = {
    "A": ("896e4e76a1297b39c4d0999c6753b61ade3e538ab95f5016947af5aa1b3113d9",
          "d5be42f1a4ba621d3d72a9d2dbbc0d47238f05d4b818a774575356bc0e40f98d"),
    "B": ("2ca431c9281f70bab460d133834a2b3cbad3550e1c49451b04ae9c72a57c2053",
          "9dbf0882854e8263ac3bb0aac9282797ddcc8c4a498ba3aec29634697879226f"),
}
A = ("unset/stock", "ids/unset", "postings/ids", "postings/unset", "ordered/postings")
B = ("linear/plain", "gallop/plain", "checked/plain", "checked/linear", "checked/gallop",
     "fence/plain", "fence-checked/plain", "fence-checked/fence", "fence-checked/fence-linear",
     "fence-checked/fence-gallop")
KEYS = [(mode, turn) for mode in p.MODES for turn in ("first","repeat")]


def num(x, places=3):
    """Half-up for nonnegative ratios and milliseconds."""
    m=10**places
    n=int(Fraction(x)*m + Fraction(1,2))
    return f"{n//m}.{n%m:0{places}d}"


def select(files):
    pairs={}
    for panel in ("A","B"):
        text=files[panel+"/effects.tsv"].decode("ascii")
        for row in csv.DictReader(text.splitlines(),delimiter="\t"):
            pair=row["trial"]+"/"+row["control"]
            key=(pair,row["case"])
            if key not in pairs:
                pairs[key]={}
            cell=(row["mode"],row["turn"])
            p.check(cell not in pairs[key],"duplicate API cell")
            pairs[key][cell]=row
    return {k:[group[api] for api in KEYS] for k,group in pairs.items()}


def brief(pairs, labels):
    lines=["| Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |",
           "|---|"+"---:|"*8]
    for label in labels:
        group=pairs[label,"sum"]
        losses=sum(int(x["slower"]) for x in group)
        peak=max(Fraction(x["max_ratio"]) for x in group)
        fields=[label]+[num(x["gm"]) for x in group]+[f"{losses}/48",num(peak)]
        lines.append("| "+" | ".join(fields)+" |")
    return "\n".join(lines)


def process_totals(files, panel, labels):
    workers = list(csv.DictReader(files[panel+"/workers.tsv"].decode("ascii").splitlines(),
                                  delimiter="\t"))
    lines = ["| API | Trial / control | Worker GM | Slower blocks | Trial QPS | Control QPS | Trial peak MiB | Control peak MiB |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for mode in p.MODES:
        for label in labels:
            totals, peaks, rates = [], [], []
            for arm in label.split("/"):
                group = [w for w in workers if w["mode"]==mode and w["arm"]==arm and w["phase"]=="timed"]
                sums = [sum(int(w["elapsed_ns"]) for w in group if int(w["block"])==b) for b in range(8)]
                p.check(len(group)==24 and min(sums)>0, "worker support")
                totals.append(sums)
                rates.append(num(Fraction(len(group)*2*10**9, sum(sums)),2))
                peaks.append(num(Fraction(max(int(w["rss"]) for w in group), 1<<20),2))
            stats = tables.compare(*totals)
            fields = [tables.LABEL[mode], label, num(stats["gm"]), f"{stats['slower']}/8", *rates, *peaks]
            lines.append("| "+" | ".join(fields)+" |")
    return "\n".join(lines)


def sensitivity(pairs):
    lines = ["| Query | Trial / control | Six GMs | Slower calls | Leave one pair out |",
             "|---|---|---:|---:|---:|"]
    for case in p.PANELS["B"]:
        for control in ("plain", "linear", "gallop"):
            label = "checked/" + control
            cells = pairs[label, case]
            means = [Fraction(row["gm"]) for row in cells]
            omit = [Fraction(x) for row in cells for x in json.loads(row["omit_pair"])]
            losses = sum(int(row["slower"]) for row in cells)
            lines.append(f"| {case} | {label} | {num(min(means))}–{num(max(means))} | "
                         f"{losses}/48 | {num(min(omit))}–{num(max(omit))} |")
    return "\n".join(lines)


def figure(pairs):
    lines=['<svg xmlns="http://www.w3.org/2000/svg" width="1150" height="825" viewBox="0 0 1150 825" role="img" aria-labelledby="title desc">',
           '<title id="title">Matched three-query duration by API and worker pass</title>',
           '<desc id="desc">Postings reduces duration with each API. Checked steps give mixed results against linear and galloping steps. See the adjacent tables for exact comparisons.</desc>',
           '<rect width="1150" height="825" fill="#ffffff"/>',
           '<g font-family="system-ui, sans-serif" fill="#152639" font-size="15">']

    def text(x,y,v,size=15,weight=400,anchor="start",color="#152639"):
        lines.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}">{v}</text>')

    def line(x1,y1,x2,y2,color,width=1):
        lines.append(f'<path d="M {x1} {y1} L {x2} {y2}" fill="none" stroke="{color}" stroke-width="{width}"/>')

    def dot(x,y,first):
        fill,stroke=("#0b668c","#0b668c") if first else ("#fff","#bc4c13")
        lines.append(f'<circle cx="{x}" cy="{y}" r="4.6" fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>')

    text(26,34,"Trial time ÷ control time",23,700)
    text(26,60,"Geometric means of eight matched block totals. Left of 1 favors the trial.",15)
    dot(792,35,True)
    text(807,40,"Fresh process",15,600)
    dot(970,35,False)
    text(985,40,"Repeat",15,600)
    for top,labels,title,ticks in (
        (98,A,"A    Membership and seed",("0","0.35","0.70","1","1.35")),
        (383,B,"B    Merge and access",("0.65","0.75","0.85","0.95","1","1.10")),
    ):
        text(26,top,title,17,700)
        lo,hi=Fraction(ticks[0]),Fraction(ticks[-1])
        y0=top+31
        for i,label in enumerate(labels):
            y=y0+36*i
            if i%2==0:
                lines.append(f'<rect x="16" y="{y-18}" width="1118" height="36" fill="#f3f6fa"/>')
            text(26,y+5,label.replace("/"," / "),14,500)
        for k,mode in enumerate(p.MODES):
            left=292+284*k
            text(left+122,top,tables.LABEL[mode],16,700,"middle")
            def pos(v):
                x=Fraction(v)
                p.check(lo <= x <= hi,"plot clipping")
                return num(left+244*(x-lo)/(hi-lo),2)
            bottom=y0+36*len(labels)-18
            for tick in ticks:
                x=pos(tick)
                primary=(tick=="1")
                line(x,y0-18,x,bottom,"#506478" if primary else "#d6dde5",2 if primary else 1)
                text(x,bottom+20,tick,13,700 if primary else 400,"middle")
            for i,label in enumerate(labels):
                y=y0+36*i
                a,b=[pos(r["gm"]) for r in pairs[label,"sum"][2*k:2*k+2]]
                line(a,y-5,b,y+5,"#8097a6",1.4)
                dot(a,y-5,True)
                dot(b,y+5,False)
    text(26,803,"Panels use different axes and query sets. All controls and individual observations accompany the figure.",14,400,color="#43566a")
    lines.extend(["</g>","</svg>",""])
    return "\n".join(lines).encode()


def present(files,index):
    p.check([v["panel"] for v in index]==["A","B"] and all(
        v["valid"] and v["plan"]==p.ORIGINAL[v["panel"]]
        and (v["close"],v["report"])==SEALS[v["panel"]] for v in index), "wrong sessions for diagnostics")
    pairs=select(files)

    def span(name,case="sum",invert=False):
        vals=[Fraction(v["gm"]) for v in pairs[name,case]]
        if invert:
            vals=[1/v for v in vals]
        decimals=2 if invert else 3
        return num(min(vals),decimals)+"–"+num(max(vals),decimals)

    def losses(name,case):
        return sum(int(v["slower"]) for v in pairs[name,case])

    def worst(name,case,field="max_ratio"):
        n=max(Fraction(v[field]) for v in pairs[name,case])
        return num(n/1000000,2)+" ms" if field=="max_delta_ns" else num(n)

    content=f"""# Candidate order changes the next join

Generating candidates from postings sped up the three-query mix in panel A by **{span("postings/unset",invert=True)}×** across the six API and pass combinations, relative to the same binary with controls unset. Restoring subject order increased time in all 48 paired totals. In the separate merge experiment, linear, galloping and checked steps each improved all six aggregate geometric means over the legacy traversal. **Checked jumps had no consistent advantage over linear or galloping steps.**

[All 2,340 responses](panels.tsv) matched the typed and ordered references. The experiment used 1,170 fresh processes for 468 untimed guard calls and 1,872 measured requests. Every API has its own clock. Each table cell is the geometric mean of trial/control over eight paired sums, with one call to each of that panel's three queries per sum. Slower counts individual paired sums across the six columns. Max is the largest observed ratio. These 48 comparisons share a machine and schedule.

![Matched time ratios for embedded IDs, embedded owned and HTTP](ratios.svg)

## A · Avoiding the full type filter

{brief(pairs,A)}

The [separate CLI observations](routes.tsv) show the IDs filter consuming 880,080 rows on each type query. Direct postings concatenate the selected predicate–object lists, yielding 44,000 or 33,000 product rows. The ordered variant instead takes the least remaining subject from the same lists. On types4, postings used a cursor for producer lookup. The ordered seed used a merge. Ordered/postings on that query ranged from {span("ordered/postings","types4")}, and the worst block reached {worst("ordered/postings","types4")}. On types3 both used cursors. Restoring order still cost time, with ratios of {span("ordered/postings","types3")}. These are whole-plan differences. They cannot isolate the cost of interleaving the lists from the cost of the downstream merge.

Feature7 has no IN expression. Its postings/unset ratios were {span("postings/unset","feature7")}, with {losses("postings/unset","feature7")} losses out of 48 and a maximum of {worst("postings/unset","feature7")}. The large weighted gain comes from the two slow type filters. It does not apply to all three queries. The candidate-unset to stock comparison is a distinct check on binary drift.

[Panel A quantiles and contributions](A/RESULTS.md) · [All A comparisons](A/effects.tsv)

## B · Holding the merge input fixed

{brief(pairs,B)}

This panel fixes ID membership, replaces types3 with feature3 and compares the same keys within each query. Linear uses the batch interface. The checked strategy proposes a position from the ID distance, verifies the adjacent keys and falls back to a galloping search if needed. Compare checked with **both** linear and gallop. Comparing only with plain also changes the traversal interface.

For dispersed feature3, checked/linear was {span("checked/linear","feature3")} and checked/gallop was {span("checked/gallop","feature3")}. For clustered types4 the corresponding ranges were {span("checked/linear","types4")} and {span("checked/gallop","types4")}. One linear/plain types4 comparison took {worst("linear/plain","types4")} times the control and added {worst("linear/plain","types4","max_delta_ns")}. The full tables retain such reversals.

{sensitivity(pairs)}

The last column gives the range of 24 estimates per row. Each leaves out one of four adjacent mirror pairs in one of six API and pass combinations. The estimates overlap. On feature3, checked stayed below linear under every omission. Some estimates crossed parity against gallop. This sensitivity check is descriptive and gives no confidence bound.

On types4 the separate CLI diagnostics showed six accepted fence batches per request. They retained 1,091 of 3,443 considered logical block visits and skipped 2,352. The checked step proved 7,332 of 7,998 jumps when fencing was requested. Both feature queries declined every fence batch. With checked steps fixed, requesting the fence was slower in {losses("fence-checked/checked","feature7")} of 48 feature7 comparisons and {losses("fence-checked/checked","feature3")} of 48 feature3 comparisons. A proof count measures exact position predictions. It does not measure wall time or physical disk reads.

[Panel B quantiles and contributions](B/RESULTS.md) · [All B comparisons](B/effects.tsv) · [Fence by step interactions](B/interactions.tsv)

## Process lifetime changes the size of the gain

The clocks above exclude process startup. For another view, the next tables sum all three worker lifetimes within each block, including opening the store, readiness checks, both calls, export and shutdown. The ratio compares those paired sums. QPS divides all 48 measured calls per arm and API by summed worker lifetimes. Peak is the largest macOS worker RSS among those 24 processes. It includes cache and mapped pages. These are whole-worker costs for this specific two-call schedule.

### Membership and seed

{process_totals(files,"A",("postings/unset",))}

### Merge steps and fence

{process_totals(files,"B",("checked/linear","checked/gallop","fence-checked/plain"))}

## Limits

The CLI observations cover 39 settings and query combinations separately from the timed processes. They support the proposed mechanisms without proving which route each timed worker took. A key-count comparison alone does not hold fixed ordering, join choice or cache effects. The schedule balances precedence but permits OS activity and warm pages. With eight blocks, nearest-rank P95 and P99 are both the maximum. These exploratory data on selected synthetic templates do not establish a default, a general workload speedup or a tail guarantee.

[Definitions, reproducibility and scope](README.md)
"""
    return {"RESULTS.md":content.encode(),"ratios.svg":figure(pairs)}
