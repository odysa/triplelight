"""Editorial summary for the four closed registrations. The source tables also drive the figure."""

import csv
import json
from fractions import Fraction

import protocol as p
import metrics
import tables

SEALS = {
    "A": [
        "4a418729875fef1d2713aefe320f91d1b5b4013da93007a3b0b45337384044b1",
        "cc74536da7c3857771cdfbb69dc2699624b0cf42bd684677889415a0c614fe9a"
    ],
    "B": [
        "a06a657c5cd9b14e6a5f51e6757aa2e40440c55c67a3862416b67fbce0cab212",
        "2b368558da676799df49a06b1327908b169fc9e2bbffab4d3b3c05b406ec6048"
    ],
    "C": [
        "818b26912b2a1e793c7ee0a3b7890e0589ccdbe1eb6477dd0de2a4ac204cc073",
        "800065432b4d92d1a78cabfd698395463c91598d1b6da532044218a4db593f08"
    ],
    "D": [
        "6f18a660106a9e2762a42c21c121902440c77d47e2bfe7ab4c3262657fa05ec1",
        "5260a3c1de41d81c8d0bdc9c683e4c4b50776e8dae37679e36729cf55e5391a2"
    ]
}
KEYS = [(mode, turn) for mode in p.MODES for turn in ("first","repeat")]


def num(x, places=3):
    """Half-up for nonnegative ratios and milliseconds."""
    m=10**places
    n=int(Fraction(x)*m + Fraction(1,2))
    return f"{n//m}.{n%m:0{places}d}"


def records(files, key):
    return list(csv.DictReader(files[key].decode("ascii").splitlines(), delimiter="\t"))


def select(files):
    pairs = {}
    for panel in p.PANELS:
        for row in records(files, panel+"/effects.tsv"):
            key = panel, row["case"], row["trial"]+"/"+row["control"]
            group = pairs.setdefault(key, {})
            cell = row["mode"],row["turn"]
            p.check(cell not in group, "duplicate API cell")
            group[cell] = row
    return {k:[group[api] for api in KEYS] for k,group in pairs.items()}


def summary(pairs, panel, labels):
    lines = ["| Case | Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |",
             "|---|---|"+"---:|"*8]
    for case, label in labels:
        group = pairs[panel, case, label]
        losses = sum(int(x["slower"]) for x in group)
        peak = max(Fraction(x["max_ratio"]) for x in group)
        fields = [case,label]+[num(x["gm"]) for x in group]+[f"{losses}/48",num(peak)]
        lines.append("| "+" | ".join(fields)+" |")
    return "\n".join(lines)


def work(files):
    lines = ["| Case | Method | Selected / considered | Reads | Payload bytes | Projected frames | Full rows decoded | Gathered / emitted |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    by_case = {(r["case"],r["arm"]):r for r in records(files,"routes.tsv") if r["panel"]=="C"}
    for case in p.PANELS["C"]:
        same = ("considered","selected_blocks","read_calls","read_bytes","emitted","allowance")
        p.check(all(by_case[case,"decode"][key] == by_case[case,"gather"][key] for key in same),
                "different frame selection or requested bytes")
        for method in ("span","decode","gather"):
            row = by_case[case,method]
            def cell(key):
                return f"{int(row[key]):,}"
            fields = [case, method, cell("selected_blocks")+" / "+cell("considered"),
                      cell("read_calls"), cell("read_bytes"), cell("projected"), cell("decoded_rows"),
                      cell("gathered")+" / "+cell("emitted")]
            lines.append("| "+" | ".join(fields)+" |")
    return "\n".join(lines)


def interaction(files):
    lines = ["| Seed | Change | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat |",
             "|---|---|"+"---:|"*6]
    rows = {(r["seed"],r["step"],r["mode"],r["turn"]):r for r in records(files,"D/interactions.tsv")
            if r["case"]=="types4"}
    for seed in ("ordered","postings"):
        for step in ("checked","gather"):
            values = [num(rows[seed,step,mode,turn]["geometric_mean"]) for mode,turn in KEYS]
            lines.append("| "+" | ".join([seed,step]+values)+" |")
    return "\n".join(lines)


def controls(files):
    rows = records(files,"D/feature7-spread.tsv")
    lines = ["| Fixed access | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Maximum |",
             "|---|"+"---:|"*7]
    for access in ("legacy","checked","gather"):
        means, peaks = [], []
        for mode,turn in KEYS:
            group = [r for r in rows if r["access"]==access and r["mode"]==mode and r["turn"]==turn]
            p.check(len(group)==8, "missing negative control")
            values = []
            for entry in group:
                times = [int(entry[a+"_ns"]) for a in ("ids","ordered","postings")]
                values.append(Fraction(max(times), min(times)))
            peaks.append(max(values))
            means.append(num(metrics.geometric(values)))
        lines.append("| "+" | ".join([access]+means+[num(max(peaks))])+" |")
    return "\n".join(lines)


def sensitivity(pairs):
    lines = ["| Panel | Query | Trial / control | Six GMs | Slower calls | Leave one pair out |",
             "|---|---|---|---:|---:|---:|"]
    checks = [("C",case,"gather/decode") for case in p.PANELS["C"]]
    checks += [("D","types4",label) for label in ("ordered/postings", "ordered-checked/postings",
               "ordered-gather/ordered", "ordered-gather/postings", "ordered-gather/postings-gather")]
    checks += [("D","sum","ordered-gather/postings-gather")]
    for panel,case,label in checks:
        cells = pairs[panel,case,label]
        means = [Fraction(row["gm"]) for row in cells]
        omit = [Fraction(x) for row in cells for x in json.loads(row["omit_pair"])]
        losses = sum(int(row["slower"]) for row in cells)
        lines.append(f"| {panel} | {case} | {label} | {num(min(means))}–{num(max(means))} | "
                     f"{losses}/48 | {num(min(omit))}–{num(max(omit))} |")
    return "\n".join(lines)


def extremes(files,pairs):
    lines = ["| Panel | Query | API | Pass | Block | Trial / control | Ratio | Extra ms |",
             "|---|---|---|---|---:|---|---:|---:|"]
    for panel in p.PANELS:
        candidates = (r for (which,case,_),rows in pairs.items() if which==panel and case!="sum" for r in rows)
        r = max(candidates,key=lambda row:Fraction(row["max_ratio"]))
        # Delta and ratio maxima can occur in different blocks.
        block = int(r["ratio_block"])
        clock = r["mode"],r["turn"],r["case"],block
        times = {a["arm"]:int(a["ns"]) for a in records(files,panel+"/calls.tsv")
                 if (a["mode"],a["turn"],a["case"],int(a["block"]))==clock}
        x,y = times[r["trial"]], times[r["control"]]
        p.check(num(Fraction(x,y),6) == r["max_ratio"], "maximum block mismatch")
        fields = [panel,r["case"],tables.LABEL[r["mode"]],r["turn"],str(block),
                  r["trial"]+"/"+r["control"],num(Fraction(x,y)),num(Fraction(x-y,10**6),2)]
        lines.append("| "+" | ".join(fields)+" |")
    return "\n".join(lines)


PLOTS = (
    ("C   Gather / decode", [
        ("types4", "types4", "gather/decode"),
        ("feature7", "feature7", "gather/decode"),
        ("feature3", "feature3", "gather/decode")]),
    ("D   types4", [
        ("Ordered / postings", "types4", "ordered/postings"),
        ("Ordered + checked / postings", "types4", "ordered-checked/postings"),
        ("Ordered + gather / postings", "types4", "ordered-gather/postings"),
        ("Ordered + gather / ordered", "types4", "ordered-gather/ordered")]),
    ("D   Both request gather", [
        ("types4", "types4", "ordered-gather/postings-gather"),
        ("types3", "types3", "ordered-gather/postings-gather"),
        ("feature7", "feature7", "ordered-gather/postings-gather"),
        ("Three-query sum", "sum", "ordered-gather/postings-gather")]),
)


def figure(pairs):
    title="When does ordered input pay off?"
    lines=['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="795" viewBox="0 0 1160 795" role="img" aria-labelledby="title desc">',
           '<title id="title">'+title+'</title>',
           '<desc id="desc">Gather helps on dispersed cases with no frame pruning. On types4, subject order is slower with the legacy traversal and faster with gather. Both policies requesting gather leads to mixed total results. Companion tables give the values.</desc>',
           '<rect width="1160" height="795" fill="#ffffff"/>',
           '<g font-family="system-ui, sans-serif" fill="#152639" font-size="15">']

    def text(x,y,v,size=15,weight=400,anchor="start",color="#152639"):
        lines.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}">{v}</text>')

    def line(x1,y1,x2,y2,color,width=1):
        lines.append(f'<path d="M {x1} {y1} L {x2} {y2}" fill="none" stroke="{color}" stroke-width="{width}"/>')

    def dot(x,y,first):
        fill,stroke=("#0b668c","#0b668c") if first else ("#fff","#bc4c13")
        lines.append(f'<circle cx="{x}" cy="{y}" r="4.7" fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>')

    text(26,36,title,25,700)
    text(26,61,"Trial time ÷ control time. Left of 1 favors the trial. Eight matched blocks per point.",15)
    dot(810,36,True)
    text(824,41,"Fresh process",15,600)
    dot(982,36,False)
    text(997,41,"Repeat",15,600)
    for top,(caption,rows) in zip((104,308,551),PLOTS,strict=True):
        text(26,top,caption,17,700)
        y0=top+34
        for i,(label,case,pair) in enumerate(rows):
            y=y0+36*i
            if i%2==0:
                lines.append(f'<rect x="16" y="{y-18}" width="1123" height="36" fill="#f3f6fa"/>')
            text(26,y+5,label,15,500)
        for k,mode in enumerate(p.MODES):
            left=288+286*k
            text(left+122,top,tables.LABEL[mode],16,700,"middle")
            def pos(value):
                relative=(Fraction(value)*10-4)/14
                p.check(0 <= relative <= 1,"plot clipping")
                return num(left+245*relative,2)
            bottom=y0+36*len(rows)-18
            for tick in ("0.4","0.7","1","1.4","1.8"):
                x=pos(tick)
                primary=tick=="1"
                line(x,y0-18,x,bottom,"#506478" if primary else "#d6dde5",2 if primary else 1)
                text(x,bottom+21,tick,13,700 if primary else 400,"middle")
            for i,(_,case,pair) in enumerate(rows):
                y=y0+36*i
                cells=pairs[caption[0],case,pair]
                a,b=[pos(r["gm"]) for r in cells[2*k:2*k+2]]
                line(a,y-5,b,y+5,"#8097a6",1.4)
                dot(a,y-5,True)
                dot(b,y+5,False)
    text(26,774,"Bottom group compares ordered with object-major postings under the same gather request. Eligibility depends on the resulting plan.",14,400,color="#43566a")
    lines.extend(["</g>","</svg>",""])
    return "\n".join(lines).encode()


def process_totals(files, panel, labels):
    workers = records(files,panel+"/workers.tsv")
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


def latencies(files):
    lines = ["| Panel | Case | Arm | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat |",
             "|---|---|---|"+"---:|"*6]
    for panel, case, arms in (("C","feature7",("decode","gather")),
                              ("D","types4",("ordered","postings","ordered-gather","postings-gather"))):
        medians = {(r["arm"],r["mode"],r["turn"]):Fraction(r["linear50"])
                   for r in records(files,panel+"/latency.tsv") if r["case"]==case}
        for arm in arms:
            values = [num(medians[arm,mode,turn]/10**6,2) for mode,turn in KEYS]
            lines.append("| "+" | ".join([panel,case,arm]+values)+" |")
    return "\n".join(lines)


def present(files,index):
    p.check([v["panel"] for v in index] == list("ABCD") and all(
        v["valid"] and v["plan"] == p.ORIGINAL[v["panel"]]
        and [v["close"],v["report"]] == SEALS[v["panel"]] for v in index), "wrong sessions")
    pairs = select(files)
    d = [("types4",a) for a in ("ordered/postings","ordered-checked/ordered",
         "ordered-checked/postings","ordered-gather/ordered","ordered-gather/postings",
         "ordered-gather/postings-gather","postings-gather/postings")]
    d += [(case,"ordered-gather/postings-gather") for case in ("types3","feature7","sum")]
    d += [("sum","ordered-gather/postings")]
    c = [(case,"gather/decode") for case in ("types4","feature7","feature3","sum")]
    c += [("sum",a) for a in ("span/plain","decode/span","gather/span","gather/fence","gather/plain")]
    a = [("sum",label) for label in ("unset/stock","ids/unset","postings/ids","postings/unset","ordered/postings")]
    b = [("sum",label) for label in ("linear/plain","gallop/plain","checked/plain","checked/linear",
         "checked/gallop","fence-checked/fence-linear","fence-checked/fence-gallop")]
    def span(panel,case,label):
        values = [Fraction(row["gm"]) for row in pairs[panel,case,label]]
        return num(min(values))+"–"+num(max(values))

    n = sum(row["assigned"] for row in index)
    timed = sum(row["timed"] for row in index)
    workers = sum(row["workers"] for row in index)
    text = f"""# When does candidate order pay off?

On **types4**, ordering products by subject made the legacy plan slower in all 48 matched comparisons. That ordering also kept a merge available. When the merge could gather selected objects directly from compressed frames, the ordered plan beat ordinary postings in **41 of 48** comparisons. All six API and pass combinations favored it on geometric mean time. The effect depended on the query. On types3, the CLI selected a cursor under both orders. On the full mix with gather requested under both orders, **30 of 48 totals were slower** with ordered input.

A separate controlled comparison tests the value of extracting fewer rows. On the two dispersed feature queries the CLI diagnostics visited every considered frame under both gather and decode. Both methods reported identical read-call and byte counts for each query. Gather still beat decode in **95 of 96** paired requests. This makes a useful distinction between avoiding a block read and avoiding the expansion of rows inside that block.

![Matched duration ratios for compressed access, candidate order and the same gather request under both orders](ratios.svg)

These four panels are exploratory measurements of an opt-in build on one generated graph. The experimental patch failed its structure check. All {n:,} answers matched the typed, ordered references, including {n-timed:,} guard calls. There were {timed:,} timed requests across three APIs, with {workers:,} processes including the guards. Separate CLI observations support the proposed mechanism. They do not prove the operator taken in every timed process.

**Reading the tables.** Lower trial/control ratios favor the trial. Each API column shows the geometric mean of eight paired duration ratios. Sum adds the three case times within a block before division. Slower counts paired losses across the six columns. Max is the largest observed ratio among those 48 comparisons. A first request follows setup in a new process. Repeat uses the same process. OS pages can already be warm.

## D · Changing order and access together

Two seeds read the same predicate–object lists. Postings concatenates them in object order. Ordered interleaves them by subject ID. This matters because the next query operation joins products to makers. In [separate CLI runs](routes.tsv), types4 reached a merge after ordered seeding and a cursor after object-major seeding. The latter path had no gather marker, even when gather was requested.

{summary(pairs,"D",d)}

The reference matters. Ordered-gather divided by postings was {span("D","sum","ordered-gather/postings")} on the three-query total. That comparison also enables gather for feature7, which has no IN filter. Requesting gather on **both** sides changes the total ratio to {span("D","sum","ordered-gather/postings-gather")}. On types4 alone, the same-request ratio remained below one in each API and pass mean, with 10 paired losses. On types3 that comparison went the other way, with 43 of 48 losses. These measurements suggest pricing the order and the next access method together. They give no general threshold for choosing a seed.

### How much does the access change depend on the seed?

For types4, each interaction divides the access change under a given seed by the same change under ID membership. Each change is measured against that seed's legacy access within the same block. Values below one mean the access request helped proportionally more under the named seed.

{interaction(files)}

Gather helped ordered seeding proportionally more on the first call and less on repeat. The postings interactions also include route availability. The cursor on types4 did not execute a gather in the CLI diagnostic. [All block interactions](D/interactions.tsv) include both controls and the full mix.

### Negative control for seed settings

Feature7 contains no IN expression. Holding access fixed, compare the largest to the smallest of the three observed durations within each block. The columns show the geometric mean spread. The maximum is over all blocks and API/pass combinations for that access. Selecting extremes forces this statistic to be at least one. It describes variation and does not estimate a treatment effect.

{controls(files)}

[Raw control spreads](D/feature7-spread.tsv) · [D quantiles, losses and contributions](D/RESULTS.md)

## C · Extracting objects without expanding the whole frame

Span, decode and gather share an uncached storage stream. Span decodes every frame in the target ranges. Decode uses block fences to restrict the selection. Gather keeps that selection and extracts individual object values when the entire subject column is a verified consecutive run. Other frames receive checked full decoding. The [implementation](../iri-lanes-01/) also verifies frame checksums. Comparisons with plain and fence also change the stream interface and can change engine cache use.

{summary(pairs,"C",c)}

### Separate CLI work counts

{work(files)}

On types4, pruning cut the requested payload while splitting the reads into more calls. The worst decode/span pair reached nearly three times the control duration. On feature7 and feature3, the diagnostic selected all considered frame visits. Each gather request fully decoded just two frames. The remainder used the selective path. A projected frame still incurs recognition and checksum work. The table counts logical frame visits and requested payload bytes. These counts are not physical device traffic. The two fully decoded frames per gather request represent fallback within an admitted stream.

[C request quantiles and resources](C/RESULTS.md) · [C comparisons](C/effects.tsv)

## A and B · What changed before combining the paths?

A changes the initial membership test or seed. The CLI ID filter consumed 880,080 input rows on each type query. The postings seeds produced 44,000 rows for types4 and 33,000 for types3. The full-mix postings/unset ratio was {span("A","sum","postings/unset")}, while feature7 alone was {span("A","feature7","postings/unset")}. The same-binary default control is unset. Stock checks binary drift separately.

{summary(pairs,"A",a)}

B tests merge stepping with the ID membership policy fixed. Linear, galloping and checked all use the batch interface. The checked step verifies a predicted lower bound against its neighbors before accepting it. Against plain it also changes the traversal interface. Compare against linear and gallop to isolate the step choice.

{summary(pairs,"B",b)}

[A details](A/RESULTS.md) · [B details](B/RESULTS.md) · [B step by fence interactions](B/interactions.tsv)

## Absolute times and uncertainty

The following are interpolated median times in milliseconds. The paired ratios above use the original measurements.

{latencies(files)}

### What startup costs change

For this second view, sum the lifetimes of the three workers per block, including setup, readiness, both calls and teardown. QPS divides all 48 timed calls per API and arm by the summed lifetimes. Peak is the largest process RSS over those 24 workers. These serial rates describe the two-call process schedule. Neither the RSS nor the timing isolates the decoder.

**Panel C**

{process_totals(files,"C",("gather/decode",))}

**Panel D**

{process_totals(files,"D",("ordered-gather/postings","ordered-gather/postings-gather"))}

### Sensitivity to paired blocks

Each estimate below omits one mirrored pair at a time in a given API and pass. The last column spans 24 overlapping estimates. For types4 the ordered-gather comparison with ordinary postings remains below one under every omission. The corresponding range with gather requested on both sides reaches above one. It is a sensitivity check, without a confidence interpretation. With eight observations, nearest-rank P95 and P99 both equal the maximum.

{sensitivity(pairs)}

### Largest individual losses

Each row picks the largest ratio across the panel's single-case contrasts in the published direction. The extra time comes from that same comparison. Blocks start at zero. No outlier was excluded.

{extremes(files,pairs)}

Panels A and B revisit [earlier observations](../iri-times-01/) with a changed build. D was motivated by that earlier study. None is an independent validation of a learned threshold. The timings cover four selected synthetic queries, one machine and serial execution. Route eligibility, plan changes and background activity can all affect the result. See [methods and replay](README.md) for the structure failure, evidence boundaries and links to separate correctness investigations.
"""
    return {"RESULTS.md":text.encode(), "ratios.svg":figure(pairs)}
