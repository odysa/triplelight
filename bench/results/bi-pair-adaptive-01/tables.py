"""Derive every public table and check the original paired metrics independently."""
from collections import defaultdict
from csv import writer
from io import StringIO
from math import isclose, log, sqrt
from statistics import median
from xml.sax.saxutils import escape

from recover import need

ORDER = ("S", "O", "J", "A")
CONTRASTS = ("SO","OJ","JA","OA","SJ","SA")
PRIMARY = "first_q3_through6_ns"


def tsv(rows):
    s = StringIO()
    w = writer(s, delimiter="\t", lineterminator="\n")
    for row in rows:
        w.writerow("-" if x is None or x == "" else x for x in row)
    return s.getvalue().encode()


def keys():
    for suite in ("bsbm","bi11"):
        for api in ("ids","http"):
            for opening in ("fresh","reopen"):
                yield f"{suite}-{api}-{opening}"


def labels(key):
    scale, api, state = key.split("-")
    return (1 if scale == "bsbm" else 11, "Rust IDs" if api == "ids" else "HTTP", state)


def ready(s):
    e = s["end"]
    return e["ready_ns"] - e["start_ns"] if "ready_ns" in e else s["engine_open_ns"]


def workers(sessions):
    yield ("session","suite","api","arm","phase","block","position","opening","store","start_ns",
           "exit_ns","ready_ns","engine_open_ns","rss_bytes","user_s","system_s","rc")
    for s in sessions:
        j, e = s["job"], s["end"]
        yield (j["name"], j["suite"], j["api"], j["arm"], j["phase"], j["block"],
               j["position"], j["opening"], j["store"], e["start_ns"], e["exit_ns"],
               ready(s), s["engine_open_ns"], e["rss_bytes"], e["user_seconds"], e["system_seconds"], e["rc"])


def references(index):
    yield ("suite","query","rows","wire_sha256","observed_ordered_sha256","reference_ordered_sha256","observed_bag_sha256","reference_bag_sha256")
    for (suite,key), r in sorted(index.items()):
        yield (suite,key,r["rows"],r["wire_sha256"],r["typed_sha256"],r["target"],r["bag_sha256"],r["reference_bag"])


def calls(sessions):
    yield ("session","turn","step","query","status","ns","drop_ns","http_status","strategy",
           "pair_event","pair_mode","pair_gate","trace_us")
    for s in sessions:
        for r in s["samples"]:
            trace = r["trace"] or {}
            pair = trace.get("pair") or [{}]
            yield (s["job"]["name"], r["turn"], r["step"], r["key"], r["status"], r["ns"],
                   r.get("drop_ns"), r.get("http"), trace.get("strategy") or ",".join(trace.get("strategies",[])),
                   pair[0].get("status"), trace.get("guard"), trace.get("gate"), trace.get("microseconds"))


def diagnostics(activations, sessions):
    yield ("suite_phase_api_arm","dense","columns","pair","other_control","pair_seen","pair_ready",
           "pair_hit","pair_gate_columns","second_strategy","second_key_reason","key_bytes",
           "value_bytes","pair_bytes","second_total_resident","tie_bypasses")
    by_arm = {"-".join(s["job"][k] for k in ("suite","phase","api","arm")):s for s in sessions}
    need(by_arm.keys() == activations.keys(), "activation labels")
    for k, a in sorted(activations.items()):
        counts = [a["strategies"][name] for name in ("dense","columns","pair","control")]
        need(sum(counts) == 16, "diagnostic denominator")
        samples = by_arm[k]["samples"]
        second = samples[1]["trace"]
        key, value = second["columns"]
        pair = second["pair"][0]["bytes"] if second["pair"] else 0
        resident = value["resident"] + pair
        ties = sum(r["key"] in ("tie_limit", "error_limit") and not r["trace"].get("pair")
                   for r in samples)
        yield (k, *counts, *(a["pair"][stage] for stage in ("seen","ready","hit")),
               a["columns_gate"], second["strategy"], key["reason"], key["bytes"],
               value["bytes"], pair, resident, ties)


def measured(session):
    ns = [x["ns"] for x in session["samples"]]
    end = session["end"]
    opened = ready(session)
    hits = all(r["status"] == "exact" for r in session["samples"])
    row = dict(ready_ns=opened, rss_bytes=end["rss_bytes"], first_q3_open_plus1_ns=opened+ns[0],
               first_q3_open_plus6_ns=opened+sum(ns[:6]), q3_total12_ns=sum(ns[:6]+ns[8:14]))
    if hits:
        row.update(all_ns=sum(ns), process_ns=end["exit_ns"]-end["start_ns"])
    for prefix, sweep in (("first",ns[:8]), ("repeat",ns[8:])):
        measures = dict(q3_1=sweep[0],q3_2=sweep[1],q3_through2=sum(sweep[:2]),
                        q3_through6=sum(sweep[:6]),q3_median_3_6=median(sweep[2:6]),q1=sweep[6])
        if hits:
            measures.update(q4=sweep[7],all=sum(sweep))
        row.update({f"{prefix}_{k}_ns":v for k,v in measures.items()})
    extra = {f"through_{i}":sum(ns[:i]) for i in range(1,7)}
    extra.update(admission_and_hits=sum(ns[1:6]), median_3_6=median(ns[2:6]),
                 ready_plus_six=opened+sum(ns[:6]), repeat=sum(ns[8:14]), twelve=row["q3_total12_ns"])
    return row, extra


def crosscheck(sessions, effects):
    """Raw clocks are authoritative. Exclude comparisons spanning historical misses."""
    extra = defaultdict(lambda: defaultdict(dict))
    need(set(effects) == set(keys()), "panel set")
    for s in sessions:
        j = s["job"]
        k = "-".join(j[x] for x in ("suite","api","opening"))
        row, more = measured(s)
        need(row == effects[k]["blocks"][j["block"]][j["arm"]], "driver measure differs")
        extra[k][j["block"]][j["arm"]] = more
    for k, panel in effects.items():
        blocks = panel["blocks"]
        need(list(blocks) == ([1,3] if k.endswith("-fresh") else [2,4]), "block pair")
        need(len(panel["ratios"]) == len(CONTRASTS), "contrast count")
        for left, right in CONTRASTS:
            checks = panel["ratios"][f"{left}_over_{right}"]
            allowed = set(next(iter(blocks.values()))["A"])
            if k.startswith("bi11-"):
                allowed.remove("rss_bytes")
            need(allowed == set(checks), "missing or inadmissible metric")
            for metric, obs in checks.items():
                pair = [b[left][metric] / b[right][metric] for b in blocks.values()]
                gm = sqrt(pair[0] * pair[1])
                losses = [i for i, v in zip(blocks,pair) if v < 1]
                need(obs["ratios"] == pair and isclose(obs["gm"],gm,rel_tol=1e-12)
                     and obs["losses"] == losses, "paired comparison mismatch")
    return extra


def ratios(rows, left, right, metric):
    values = [(i,b[left][metric],b[right][metric]) for i,b in rows.items()]
    a, b = [x / y for _,x,y in values]
    losses = ",".join(str(i) for i,x,y in values if x < y)
    return values, (a,b), sqrt(a*b), losses


def effects_rows(effects):
    yield ("panel","metric","control","treatment","block_1","control_1","treatment_1","ratio_1",
           "block_2","control_2","treatment_2","ratio_2","geomean","treatment_loss_blocks")
    for k in keys():
        panel = effects[k]
        for l,r in CONTRASTS:
            for metric in sorted(panel["ratios"][f"{l}_over_{r}"]):
                values, pair, gm, losses = ratios(panel["blocks"],l,r,metric)
                yield (k, metric, l, r, *values[0], f"{pair[0]:.8f}", *values[1], f"{pair[1]:.8f}",
                       f"{gm:.8f}", losses)


def sensitivity(extra):
    yield ("panel","control","treatment","window","block_ratio_1","block_ratio_2","geomean",
           "ratio_of_sums","treatment_loss_blocks")
    for k in keys():
        for l in "SOJ":
            for metric in next(iter(extra[k].values()))["A"]:
                values, pair, gm, lost = ratios(extra[k],l,"A",metric)
                total = sum(v[1] for v in values) / sum(v[2] for v in values)
                yield (k,l,"A",metric,*(f"{n:.8f}" for n in (*pair, gm, total)),lost)


def summary(effects):
    lines = ["# First six Q3 requests", "",
             "Elapsed milliseconds average two processes per arm. The four ratios are geometric means of "
             "two within-block ratios. Parentheses list each block in which the denominator took longer. "
             "S is stock, O the changed binary with its selector absent, J forced projection and A adaptive.",
             "", "| Scale | API | Start | S ms | O ms | J ms | A ms | S/A | O/A | J/A | S/O |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for key in keys():
        blocks = effects[key]["blocks"]
        row = list(map(str, labels(key)))
        row += [f"{sum(b[a][PRIMARY] for b in blocks.values()) / 2e6:,.2f}" for a in ORDER]
        for l,r in ("SA","OA","JA","SO"):
            _, _, gm, lost = ratios(blocks,l,r,PRIMARY)
            row.append(f"{gm:.4f}" + (f" ({lost})" if lost else ""))
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## Horizon and opening sensitivity", "",
              "Each number is a control-to-adaptive ratio. The last column includes the Q3 repeat after "
              "Q1 and Q4, with both controls excluded from the sum. [Every block and window](sensitivity.tsv) "
              "also gives the ratio of sums. [All registered comparisons](effects.tsv) retain all eligible "
              "contrasts, including Q1 and the losses for each block.",
              "", "| Scale | API | Start | Control | First | Second | First two | Median 3–6 | Ready + six | Repeat | All 12 |",
              "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    fields = ("first_q3_1_ns","first_q3_2_ns","first_q3_through2_ns","first_q3_median_3_6_ns",
              "first_q3_open_plus6_ns","repeat_q3_through6_ns","q3_total12_ns")
    for key in keys():
        for arm in "SOJ":
            row = [*map(str,labels(key)),arm]
            for field in fields:
                _, _, gm, lost = ratios(effects[key]["blocks"],arm,"A",field)
                row.append(f"{gm:.3f}" + (f" ({lost})" if lost else ""))
            lines.append("| " + " | ".join(row) + " |")
    return ("\n".join(lines)+"\n").encode()


def chart(effects):
    ink, muted = "#142D3A", "#476072"
    colors = {"S":"#495EA3","O":"#007866","J":"#AC4B05"}
    right = {"S":905, "O":1005, "J":1105}
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="1170" height="756" viewBox="0 0 1170 756" role="img" aria-labelledby="title desc">',
             '<title id="title">Elapsed time for six Q3 queries relative to adaptive execution</title>',
             '<desc id="desc">For each scale, API and opening, two circles mark block ratios. '
             'Adaptive beats projection in every scale 1 block and ordinary execution in every scale 11 block. '
             'On scale 1 it loses six of eight blocks against ordinary execution.</desc>',
             '<rect width="1170" height="756" rx="10" fill="#FFFFFF"/>',
             '<g font-family="Arial, Helvetica, sans-serif" font-variant-numeric="tabular-nums">']

    def text(x, y, label, size=15, color=ink, weight=400, anchor="start"):
        lines.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{color}" text-anchor="{anchor}">{escape(label)}</text>')

    def x(r):
        need(0.68 <= r <= 4.8, "chart clipping")
        return 209 + 609 * log(r / 0.68) / log(4.8 / 0.68)

    text(26,37,"Does the adaptive gate choose the faster path?",26,weight=700)
    text(26,64,"First six Q3 requests  ·  control time ÷ adaptive time  ·  two matched blocks per row",17,muted)
    for i,(arm,label) in enumerate((("S","Stock"),("O","Selector off"),("J","Projection"))):
        xx = [28,152,326][i]
        lines.append(f'<circle cx="{xx+6}" cy="92" r="5" fill="{colors[arm]}"/>')
        text(xx+19,97,label,16,colors[arm],700)
    text(855,97,"Geometric mean of block ratios",15,muted)
    for arm in "SOJ":
        text(right[arm],123,{"S":"Stock","O":"Off","J":"Forced"}[arm],15,colors[arm],700,"middle")
    for start, title in ((145,"Scale 1  ·  both columns admitted"), (415,"Scale 11  ·  key column rejected")):
        lines.append(f'<rect x="17" y="{start-16}" width="1136" height="28" rx="4" fill="#E8F1F3"/>')
        text(29,start+4,title,16,ink,700)
        for i in range(4):
            if i % 2:
                lines.append(f'<rect x="17" y="{start+15+i*58}" width="1136" height="58" fill="#F5F8FA"/>')
        for r in (0.75,1,1.5,2,3,4):
            xx = x(r)
            color = "#596D77" if r == 1 else "#D4DEE3"
            lines.append(f'<path d="M{xx:.2f} {start+15}v232" stroke="{color}" stroke-width="{2 if r==1 else 1}"/>')
    for i,key in enumerate(keys()):
        _, api, opening = labels(key)
        y = 189 + i//4*270 + (i%4)*58
        text(29,y-2,api,16,weight=700)
        text(29,y+16,opening.capitalize(),14,muted)
        for j,arm in enumerate("SOJ"):
            _, pair, gm, _ = ratios(effects[key]["blocks"],arm,"A",PRIMARY)
            a,b = map(x,pair)
            yy = y + (j-1)*14
            color = colors[arm]
            lines.append(f'<path d="M{a:.2f} {yy} H{b:.2f}" stroke="{color}" stroke-width="2"/>')
            for px,fill in ((a,"white"),(b,color)):
                lines.append(f'<circle cx="{px:.2f}" cy="{yy}" r="4.3" fill="{fill}" stroke="{color}" stroke-width="2"/>')
            text(right[arm],y+5,f"{gm:.3f}×",17,color,700,"middle")
    for r in (0.75,1,1.5,2,3,4):
        text(f"{x(r):.2f}",683,f"{r:g}×",14,muted,700 if r==1 else 400,"middle")
    text(29,712,"Below 1× favors the control. Above 1× favors adaptive. The ratio axis is logarithmic.",15,ink,700)
    text(29,736,"Open circle = earlier block. Filled circle = later block. Lines connect observations. Opening and Q4 times are excluded.",14,muted)
    return ("\n".join([*lines,"</g>","</svg>"])+"\n").encode()


def outputs(sessions, activated, effects, index):
    extra = crosscheck(sessions[32:], effects)
    return {"calls.tsv":tsv(calls(sessions)), "workers.tsv":tsv(workers(sessions)),
            "answers.tsv":tsv(references(index)), "diagnostics.tsv":tsv(diagnostics(activated, sessions[:32])),
            "effects.tsv":tsv(effects_rows(effects)), "sensitivity.tsv":tsv(sensitivity(extra)),
            "RESULTS.md":summary(effects), "gate.svg":chart(effects)}
