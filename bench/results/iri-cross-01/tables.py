"""Small deterministic tables. Compare paired durations at the block level, separately per clock."""

from fractions import Fraction

import contract as c
import metrics as m
import protocol as p

LABEL = {"ids": "Rust IDs", "owned": "Rust owned", "http": "HTTP"}
FOCUS = {
    "A": ("unset/stock", "ids/unset", "postings/unset", "postings/ids", "ordered/ids", "ordered/postings", "ordered/unset"),
    "B": ("linear/plain", "gallop/plain", "checked/plain", "gallop/linear", "checked/linear",
          "checked/gallop", "fence/plain", "fence-linear/fence", "fence-gallop/fence",
          "fence-checked/fence", "fence-gallop/fence-linear", "fence-checked/fence-linear",
          "fence-checked/fence-gallop", "fence-checked/checked", "fence-checked/plain"),
    "C": ("fence/plain", "span/plain", "decode/span", "gather/decode", "gather/span", "decode/plain", "gather/plain", "gather/fence"),
    "D": ("ids-checked/ids","ids-gather/ids","ordered-checked/ordered","ordered-gather/ordered",
          "postings-checked/postings","postings-gather/postings","ordered/postings",
          "ordered-checked/postings","ordered-gather/postings","ordered-gather/postings-gather",
          "ordered-checked/postings-checked","ordered-gather/ordered-checked"),
}


def signed(value):
    return ("-" if value < 0 else "") + m.decimal(abs(value))


def tails(values):
    """Both nearest rank and linear interpolation at zero-based rank (n-1)*q."""
    x = sorted(map(Fraction, values))
    out = {}
    for q in (50, 95, 99):
        at, d = divmod(q*(len(x)-1), 100)
        line = x[at] + (x[min(at+1, len(x)-1)]-x[at])*Fraction(d,100)
        out["rank"+str(q)] = m.decimal(x[(q*len(x)+99)//100-1])
        out["linear"+str(q)] = m.decimal(line)
    return out


def compare(x, y):
    ratios = [Fraction(a,b) for a,b in zip(x,y,strict=True)]
    diffs = [a-b for a,b in zip(x,y,strict=True)]
    return dict(gm=m.geometric(ratios), pooled=m.decimal(Fraction(sum(x), sum(y))),
                slower=sum(d>0 for d in diffs), ties=diffs.count(0), **tails(ratios),
                max_ratio=m.decimal(max(ratios)), ratio_block=ratios.index(max(ratios)),
                max_delta_ns=max(diffs), delta_block=diffs.index(max(diffs)))


def profiles(report, reg, calls):
    blocks, cases = reg["blocks"], p.PANELS[reg["panel"]]
    times = {(r["mode"], r["case"], r["arm"], r["turn"], r["block"]): r["ns"]
             for r in calls if r["phase"] == "timed"}

    positions = {(r["mode"], r["case"], r["arm"], r["block"]):r["position"]
                 for r in calls if r["phase"]=="timed" and r["turn"]=="first"}

    def vector(mode, case, arm, turn):
        names = cases if case == "sum" else (case,)
        return [sum(times[mode, q, arm, turn, b] for q in names) for b in range(blocks)]

    latency, effects, repeat = [], [], []
    for row in report["profiles"]:
        keys = {k:row[k] for k in ("mode", "case", "arm")}
        v = vector(**keys,turn=row["turn"])
        p.check(m.rank(v) == row["api_ns"], "nearest rank")
        latency.append(dict(**keys, turn=row["turn"], requests=row["requests"],
                       total_ns=sum(v), api_qps=row["api_qps"], wall_qps=row["wall_qps"],
                       **tails(v), **{"wall_"+k:ns for k,ns in row["wall_ns"].items()}))
        if row["turn"] == "first":
            repeat.append(dict(**keys, **compare(vector(**keys,turn="repeat"),v)))
    for row in report["contrasts"]:
        mode,case,turn = row["mode"],row["case"],row["turn"]
        trial,control = row["trial"],row["control"]
        x, y = (vector(mode,case,arm,turn) for arm in (trial,control))
        overall = sum(vector(mode,"sum",control,turn))
        stats = compare(x,y)
        p.check(stats["gm"] == row["geometric_mean"] and stats["pooled"] == row["pooled"]
                and stats["slower"] == row["slower"] and stats["max_ratio"] == row["worst"]
                and stats["linear50"] == row["median"], "contrast drift")
        # D registered ordered/postings. The generic acquisition ledger stored
        # the opposite orientation. Recompute its reciprocal per block before
        # any means, quantiles, attribution or order checks.
        if reg["panel"]=="D" and trial.startswith("postings") and control.startswith("ordered"):
            trial,control = control,trial
            x,y = y,x
            stats = compare(x,y)
            overall = sum(vector(mode,"sum",control,turn))
            ratios = [Fraction(a,b) for a,b in zip(x,y,strict=True)]
            row = m.assess(ratios)
            if case != "sum":
                flags = [positions[mode,case,trial,i] < positions[mode,case,control,i] for i in range(blocks)]
                p.check(sum(flags)*2==blocks, "unbalanced D precedence")
                row["trial_first"] = m.geometric([v for v,t in zip(ratios,flags,strict=True) if t])
                row["control_first"] = m.geometric([v for v,t in zip(ratios,flags,strict=True) if not t])
        effects.append(dict(mode=mode, turn=turn, case=case, trial=trial, control=control,
                            trial_ns=sum(x), control_ns=sum(y), **stats,
                            saving_pp=signed(Fraction(100*(sum(y)-sum(x)),overall)),
                            weight_pp=m.decimal(Fraction(100*sum(y),overall)),
                            trial_first=row.get("trial_first"), control_first=row.get("control_first"),
                            mirror=row["mirrored"], omit_pair=row["omit_pair"]))
    return latency,effects,repeat


def table(rows):
    return c.tsv(list(rows[0]), rows)


def pct(text):
    # Signed saving, two decimal places. Never report a negative zero.
    scaled = int(Fraction(text)*100+(1 if not text.startswith("-") else -1)*Fraction(1,2))
    return ("−" if scaled < 0 else "+" if scaled > 0 else "") + f"{abs(scaled)//100}.{abs(scaled)%100:02d}"


def hundredths(value):
    x = int(Fraction(value)*100+Fraction(1,2))
    return f"{x//100}.{x%100:02d}"


def absolute(mode, arms, latency, process):
    totals = {(r["arm"],r["turn"]):r for r in latency if r["mode"] == mode and r["case"] == "sum"}
    lines = ["| Arm | First ms P50 / P95 / P99 | Repeat ms P50 / P95 / P99 | First QPS | Repeat QPS | Max RSS MiB |",
             "|---|---:|---:|---:|---:|---:|"]
    for arm in arms:
        passes = [totals[arm,turn] for turn in ("first","repeat")]
        tails = [" / ".join(hundredths(Fraction(row["linear"+q])/1000000) for q in ("50","95","99"))
                 for row in passes]
        rss = max(r["max_rss"] for r in process if r["mode"]==mode and r["arm"]==arm)
        fields = [arm, *tails, *[hundredths(row["api_qps"]) for row in passes],
                  hundredths(Fraction(rss, 1<<20))]
        lines.append("| "+" | ".join(fields)+" |")
    return lines


def brief(report, reg, effects, repeat, latency):
    panel, blocks = reg["panel"],reg["blocks"]
    cases = p.PANELS[panel]
    labels = [a.split("/") for a in FOCUS[panel]]
    arms = list(p.policies(panel, "stock" in reg["builds"]))
    rows = {(e["mode"],e["trial"],e["control"],e["turn"],e["case"]):e for e in effects}
    warmth = {(w["mode"],w["arm"],w["case"]):w for w in repeat}
    n = sum(x["assigned"] for x in report["coverage"])
    timed = sum(x["assigned"] for x in report["coverage"] if x["phase"]=="timed")
    lines = [f"# Panel {panel} · {blocks} matched blocks", "",
             f"All {n:,} responses matched, including {n-timed:,} guard calls. "
             f"The tables use the other {timed:,} calls. Each sample sums one call to each of three "
             "queries in distinct workers. An independent activation check is required to attribute effects.", "",
             "Lower duration ratios favor the numerator. GM is the geometric mean of paired block ratios. "
             "Pooled divides total trial time by total control time. Quantiles interpolate paired ratios. "
             "Each signed contribution is a saving in percentage points of pooled control time. "
             "The three contributions sum to 100 × (1 − pooled) before rounding.", "",
             "Absolute times are interpolated quantiles of the three-query block sums. "
             "QPS divides the request count by summed API seconds. Max RSS is the largest worker peak "
             "across the measured cases and blocks. The worker serves both passes.", ""]
    for mode in p.MODES:
        lines.extend([f"## {LABEL[mode]}", ""])
        lines.extend(absolute(mode, arms, latency, report["processes"]))
        lines.extend(["",
            "| Trial / control | Pass | GM | Pooled | P50 | P95 | P99 | Max | Slower | " + " | ".join(cases) + " |",
            "|---|---|"+"---:|"*10])
        for trial,control in labels:
            if control not in arms:
                continue
            for turn in ("first","repeat"):
                key = (mode,trial,control,turn)
                x = rows[key+("sum",)]
                vals = [x[k] for k in ("gm","pooled","linear50","linear95","linear99","max_ratio")]
                pp = [pct(rows[key+(q,)]["saving_pp"]) for q in cases]
                fields = [trial+" / "+control,turn,*vals,f"{x['slower']}/{blocks}",*pp]
                lines.append("| "+" | ".join(fields)+" |")
        lines.extend(["","| Repeat / first | GM | Pooled | P50 | P95 | P99 | Max | Slower |",
                      "|---|"+"---:|"*7])
        for arm in arms:
            x = warmth[mode,arm,"sum"]
            fields = [arm]+[x[k] for k in ("gm","pooled","linear50","linear95","linear99","max_ratio")]
            lines.append("| "+" | ".join(fields)+f" | {x['slower']}/{blocks} |")
        lines.append("")
    lines.extend(["[All paired contrasts and case contributions](effects.tsv) · [Latency and QPS](latency.tsv) · "
                  "[Repeat versus first](repeat.tsv) · [Process resources](processes.tsv)", "",
                  "The maximum is one observed ratio. Nearest-rank P95 and P99 are both that maximum. "
                  "These samples are too small for a population tail estimate. All controls, guards and "
                  "losses remain in the per-call and per-worker records.", ""])
    return "\n".join(lines).encode()


def spread(calls, blocks):
    times = {(c["mode"],c["turn"],c["arm"],c["block"]): c["ns"]
             for c in calls if c["phase"]=="timed" and c["case"]=="feature7"}
    rows=[]
    for mode in p.MODES:
        for turn in ("first","repeat"):
            for suffix in ("","-checked","-gather"):
                for b in range(blocks):
                    ns = {seed:times[mode,turn,seed+suffix,b] for seed in ("ids","ordered","postings")}
                    rows.append(dict(mode=mode,turn=turn,access=suffix[1:] or "legacy",block=b,
                                     ids_ns=ns["ids"],ordered_ns=ns["ordered"],postings_ns=ns["postings"],
                                     spread=m.decimal(Fraction(max(ns.values()),min(ns.values())))))
    return rows


def render(report, reg, calls):
    files = {"coverage.tsv":table(report["coverage"])}
    if not report["valid"]:
        files["RESULTS.md"] = (f'# Panel {reg["panel"]} did not qualify\n\n'
            'See [coverage](coverage.tsv), [workers](workers.tsv) and [calls](calls.tsv). '
            'No timing comparisons were made.\n').encode()
        return files
    latency,effects,repeat = profiles(report, reg, calls)
    files.update({"latency.tsv":table(latency), "effects.tsv":table(effects), "repeat.tsv":table(repeat),
                  "RESULTS.md":brief(report,reg,effects,repeat,latency)})
    rows=[]
    for item in report["processes"]:
        row={}
        for k,v in item.items():
            if isinstance(v,dict):
                row.update({k+"_"+q:x for q,x in v.items()})
            else:
                row[k]=v
        rows.append(row)
    files["processes.tsv"]=table(rows)
    if reg["panel"]=="D":
        files["feature7-spread.tsv"] = table(spread(calls,reg["blocks"]))
    if report["interactions"]:
        files["interactions.tsv"]=table(report["interactions"])
    return files
