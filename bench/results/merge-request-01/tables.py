"""Derive the public tables and figure from independently replayed calls."""
import csv
from io import StringIO
from statistics import geometric_mean as gm, median

import protocol as p

NAMES = {"ids":"Rust IDs", "owned":"Rust owned", "http":"HTTP"}
CASES = {"types4":"Admitted", "feature7":"Declined", "types3":"No merge"}
PASSES = ("First", "Repeat")
COMPARISONS = ("FO", "OU", "US", "FS", "OS", "FU")


def tsv(rows, fill=True):
    buf = StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    header = list(rows[0])
    writer.writerow(header)
    for row in rows:
        p.check(header == list(row), "table schema drift")
        writer.writerow("-" if fill and (v == "" or v is None) else v for v in row.values())
    return buf.getvalue().encode()


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        p.check(len(row) == len(headers), "table width")
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def worker_rows(report, records):
    rows = []
    for w, record in zip(report["workers"], records, strict=True):
        r = record["receipt"]
        rows.append(dict(slot=w["slot"], mode=w["mode"], arm=w["arm"], phase=w["phase"],
                         block=w["block"], exit=r["exit"], start_ns=r["start"], open_ns=w["open_ns"],
                         elapsed_ns=w["elapsed_ns"], rss_bytes=w["rss"], user_us=w["user_us"],
                         kernel_us=w["kernel_us"], load1_before=r["load_before"][0], load1_after=r["load_after"][0],
                         receipt=w["receipt"]))
    return rows


def summary(report):
    rows = []
    for v in report["contrasts"]:
        omitted = v["leave_one_pair_out"]
        rows.append(dict(mode=v["mode"], turn=v["turn"], case=v["case"], trial=v["trial"],
                         control=v["control"], gm=f"{v['geometric_mean']:.8f}", slower=v["slower"],
                         ties=v["ties"], worst=f"{v['worst']:.8f}", median=f"{v['median_ratio']:.8f}",
                         sum_ratio=f"{v['sum_ratio']:.8f}", even=f"{v['even_blocks']:.8f}",
                         odd=f"{v['odd_blocks']:.8f}", omit_min=f"{min(omitted):.8f}",
                         omit_max=f"{max(omitted):.8f}", **{f"{a}_{tail}_ns": v[a+"_ns"][tail]
                         for a in ("trial", "control") for tail in ("p50","p95","p99")}))
    return rows


def cells(report, workers):
    rows = []
    for proc in report["processes"]:
        mode, arm = proc["mode"], proc["arm"]
        group = [w for w in workers if w["mode"] == mode and w["arm"] == arm and w["phase"] == "timed"]
        profiles = [v for v in report["profiles"] if v["mode"] == mode and v["arm"] == arm]
        p.check([v["turn"] for v in profiles] == [0, 1], "turn order")
        rows.append(dict(mode=mode, arm=arm, n=len(group), open_p50_ns=proc["open_ns"]["p50"],
                         rss_median_bytes=median(w["rss_bytes"] for w in group), rss_max_bytes=proc["max_rss"],
                         user_us=sum(w["user_us"] for w in group), kernel_us=sum(w["kernel_us"] for w in group),
                         elapsed_qps=f"{proc['elapsed_qps']:.6f}", **{
                             f"{label}_{stat}": f"{profile[stat]:.6f}" if stat == "service_qps" else profile[stat]
                             for label, profile in zip(("first", "repeat"), profiles, strict=True)
                             for stat in ("service_qps","p50","p95","p99")}))
    return rows


def context(report, calls):
    elapsed = {(r["mode"], r["turn"], r["case"], r["arm"], r["block"]): r
               for r in calls if r["phase"] == "timed"}
    control = {(x["mode"], x["turn"], x["case"]):x for x in report["contrasts"]
               if x["trial"]+x["control"] == "FO"}
    result = []
    for mode in p.MODES:
        for turn in (0, 1):
            for case in p.CASES:
                refs = control[mode, turn, case]
                baseline = control[mode, turn, "types3"]["ratios"]
                for block, ratio in enumerate(refs["ratios"]):
                    f, o = [elapsed[mode, turn, case, key, block] for key in "FO"]
                    p.check(f["pos"] == o["pos"], "unmatched order")
                    relative = ratio / baseline[block] if case != "types3" else None
                    result.append(dict(mode=mode, turn=turn, case=case, block=block, pos=f["pos"],
                                       first_arm="F" if f["slot"] < o["slot"] else "O",
                                       f_ns=f["ns"], o_ns=o["ns"], delta_ns=f["ns"]-o["ns"],
                                       ratio=ratio, wall_ratio=f["wall_ns"]/o["wall_ns"],
                                       types3_ratio=baseline[block], relative_to_types3=relative))
    return result


def sensitivity(raw):
    rows = []
    for mode in p.MODES:
        for turn in (0, 1):
            for case in p.CASES:
                group = [r for r in raw if (r["mode"],r["turn"],r["case"]) == (mode,turn,case)]
                totals = []
                for label in "FO":
                    vals = [v["ratio"] for v in group if v["first_arm"] == label]
                    p.check(len(vals) == 6, "order imbalance")
                    totals.append(f"{gm(vals):.4f}")
                relative = [v["relative_to_types3"] for v in group]
                probe = "—"
                if case != "types3":
                    omitted = [gm(relative[:i]+relative[i+2:]) for i in range(0,12,2)]
                    probe = f"{gm(relative):.4f} [{min(omitted):.4f}, {max(omitted):.4f}]"
                rows.append([NAMES[mode], PASSES[turn], case, *totals,
                             f"{gm(v['wall_ratio'] for v in group):.4f}", probe])
    return table(["API","Pass","Query","F first","O first","Wall","Relative to types3"],rows)


def sequence(rows):
    """Exploratory first-pass comparisons before versus after types4 in a worker."""
    positions = {(r["mode"], r["block"]): r["pos"] for r in rows
                 if r["case"] == "types4" and r["turn"] == 0}
    detail = []
    for mode in p.MODES:
        for case in ("types3", "feature7"):
            for preceding in (False, True):
                group = [r for r in rows if r["case"] == case and r["mode"] == mode and r["turn"] == 0
                         and (positions[mode,r["block"]] < r["pos"]) == preceding]
                blocks = [g["block"] for g in group]
                p.check(len(group) == 6 and all((b ^ 1) in blocks for b in blocks), "sequence support")
                terms = [r["ratio"] for r in group]
                omits = [gm(terms[:i]+terms[i+2:]) for i in range(0, 6, 2)]
                detail.append([NAMES[mode], case, "After" if preceding else "Before",
                               ", ".join(map(str, blocks)), f"{gm(terms):.4f}",
                               f"{min(omits):.4f}–{max(omits):.4f}", sum(v > 1 for v in terms)])
    return table(["API", "Query", "Relative to types4", "Blocks", "F/O", "Omit one pair", "Losses"], detail)


def details(report, cells, raw):
    sections = ["# Paired times, control costs and process resources",
                "Each cell uses twelve matched blocks. Ratios divide trial time by control time. "
                "Below one favors the trial. Counts are blocks where the trial was slower. "
                "The [complete ledger](pairs.tsv) retains all 1,296 paired observations. "
                "The six comparisons reuse the same four observations per case, pass and block.",
                "## Request and build controls"]
    contrasts = {(x["mode"],x["turn"],x["case"],x["trial"]+x["control"]):x for x in report["contrasts"]}
    rows, times = [], []
    for case in p.CASES:
        for mode in p.MODES:
            for turn in (0,1):
                names = [case, NAMES[mode], PASSES[turn]]
                cs = [contrasts[mode,turn,case,t] for t in COMPARISONS]
                rows.append(names + [f"{c['geometric_mean']:.4f} ({c['slower']})" for c in cs])
                c = cs[0]
                a, b = c["trial_ns"], c["control_ns"]
                gaps = [r["delta_ns"] for r in raw if (r["mode"],r["case"],r["turn"]) == (mode,case,turn)]
                times.append(names + [f"{x['p50']/1e6:.3f}" for x in (b,a)]
                             + [f"{x['p95']/1e6:.3f}" for x in (b,a)]
                             + [f"{median(gaps)/1e6:+.3f}", f"{c['worst']:.4f}"])
    fields = ["Query","API","Pass"]
    sections.append(table(fields+[x+"/"+y for x,y in COMPARISONS], rows))
    sections += ["## API clocks for the fence request",
                 "Times are milliseconds. Each p50 is the sixth ordered time. With twelve observations, "
                 "nearest-rank p95 and p99 both equal the maximum. The signed median difference uses all "
                 "twelve matched differences, averaging the middle two. Worst is the largest individual F/O.",
                 table(fields+["O p50","F p50","O p95/p99","F p95/p99","Median F − O","Worst F/O"], times),
                 "## Sensitivity checks",
                 "The first two columns of ratios split by which arm launched earlier within a block. "
                 "Wall uses the caller clock. The last column divides each block's F/O by its paired no-merge "
                 "F/O on types3, then takes their geometric mean. Brackets omit each adjacent mirrored pair "
                 "in turn. This exploratory normalization asks how much of the shift is shared with a second "
                 "query. Types3 has a different access path and input size, so it cannot establish a causal "
                 "correction. See the [individual ratios](context.tsv).", sensitivity(raw),
                 "## Did types4 already run?",
                 "This exploratory split uses the first pass only. Each stratum has six blocks from three "
                 "mirrored pairs. Omit one pair gives the range of geometric means after dropping each "
                 "pair in turn. Each query ordering occurs once per mirror pair. Position, sequence and "
                 "time can vary together. The second pass always follows a types4 request.",
                 sequence(raw),
                 "## Whole processes",
                 "Each row covers twelve timed starts. API rates use 36 calls per pass divided by their summed "
                 "API durations. Elapsed rates divide all 72 calls by the sum of worker lifetimes including "
                 "startup, both passes, export and teardown. CPU seconds sum user and kernel times from "
                 "individual wait records. High-water RSS values use MiB. The median RSS averages the two "
                 "middle peaks. See [all process cells](processes.tsv) and [all 168 workers](workers.tsv)."]
    strings = []
    for r in cells:
        strings.append([NAMES[r["mode"]], r["arm"], f"{r['open_p50_ns']/1e6:.2f}",
                        f"{r['rss_median_bytes']/2**20:.2f}", f"{r['rss_max_bytes']/2**20:.2f}",
                        f"{(r['user_us']+r['kernel_us'])/1e6:.3f}",
                        *[f"{float(r[k]):.3f}" for k in ("first_service_qps","repeat_service_qps","elapsed_qps")]])
    sections.append(table(["API","Arm","Open p50 ms","Median RSS","Peak RSS","CPU s","First q/s",
                           "Repeat q/s","Elapsed q/s"], strings))
    return ("\n\n".join(sections)+"\n").encode()


def figure(report):
    width, height = 1010, 678
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-labelledby="t d">',
           '<title id="t">Time with a fence request divided by explicit off</title>',
           '<desc id="d">A small reduction on the admitted query, a larger slowdown on the declined query '
           'and a reduction even in the no-merge control. Ranges omit one of six mirror pairs at a time.</desc>',
           '<rect width="100%" height="100%" fill="white"/>',
           '<g font-family="system-ui, sans-serif" fill="#18293e">']
    def text(x, y, message, size=14, weight=450, anchor="start"):
        svg.append(f'<text x="{x:.1f}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{message}</text>')
    def line(x1, x2, y1, y2, color, stroke=1):
        svg.append(f'<line x1="{x1:.2f}" x2="{x2:.2f}" y1="{y1}" y2="{y2}" stroke="{color}" stroke-width="{stroke}"/>')
    def x(v):
        p.check(.95 <= v <= 1.21, "figure range")
        return 268 + (v-.95)*2060
    text(24,31,"Does requesting the PSO fence filter pay?",23,700)
    text(24,55,"F/O compares elapsed query times in the same binary. Below 1 favors the fence request.",15)
    text(26,88,"API",14,650)
    text(153,88,"Pass",14,650)
    text(840,88,"F/O",14,650)
    text(913,88,"Losses",14,650)
    for i in range(6):
        val = .95+i*.05
        text(x(val),88,f"{val:.2f}",13,650,"middle")
    for group, (case, name) in enumerate(CASES.items()):
        top = 96+group*176
        svg.append(f'<rect x="14" y="{top}" width="982" height="170" rx="7" fill="#f3f6fa"/>')
        headline = {"types4":"6 admitted   ·   2,352 of 3,443 logical block visits skipped",
                    "feature7":"6 declined   ·   every candidate block selected",
                    "types3":"No PSO merge   ·   threshold missed"}[case]
        text(26,top+20,f"{case}    /    {headline}",15,660)
        for i in range(6):
            px = x(.95+i*.05)
            line(px,px,top+28,top+163,"#51657d" if i==1 else "#d4dfeb",1.6 if i==1 else 1)
        for n, mode in enumerate(p.MODES):
            for turn in (0,1):
                c = next(v for v in report["contrasts"] if v["mode"]==mode and v["turn"]==turn
                         and v["case"]==case and v["trial"]+v["control"]=="FO")
                y = top+39+22*(2*n+turn)
                v = c["geometric_mean"]
                lo, hi = min(c["leave_one_pair_out"]), max(c["leave_one_pair_out"])
                ink = "#007761" if v<1 else "#b44514"
                text(26,y+5,NAMES[mode],14,540)
                text(153,y+5,PASSES[turn])
                line(x(lo),x(hi),y,y,ink,3)
                for edge in (lo,hi):
                    line(x(edge),x(edge),y-4,y+4,ink,1.5)
                svg.append(f'<circle cx="{x(v):.2f}" cy="{y}" r="5" stroke="white" stroke-width="1" fill="{ink}"/>')
                text(840,y+5,f"{v:.4f}",14,570)
                text(925,y+5,f"{c['slower']}/12")
    text(24,643,"Dots show geometric means of 12 matched blocks. Lines omit each mirrored pair in turn.",14)
    text(24,664,"Losses count slower F calls. Route labels come from separate before and after diagnostics.",14)
    return ("\n".join([*svg,"</g>","</svg>"])+"\n").encode()


def outputs(report, calls, pairs, records):
    workers = worker_rows(report, records)
    processes = cells(report, workers)
    raw = context(report, calls)
    return {"calls.tsv":tsv(calls), "pairs.tsv":tsv(pairs), "workers.tsv":tsv(workers),
            "processes.tsv":tsv(processes), "contrasts.tsv":tsv(summary(report)), "context.tsv":tsv(raw),
            "RESULTS.md":details(report, processes, raw), "modes.svg":figure(report)}
