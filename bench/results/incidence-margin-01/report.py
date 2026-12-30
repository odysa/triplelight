"""Loss-preserving frame and process comparisons with independent denominators."""
from io import BytesIO

from common import CLOCKS, COMPARE, COST, encode, line, need, table
from replay import process, signs


def decomposition(f):
    v = f.cost
    naive = min(v["row_mode"],v["col_mode"])
    return [v["edges"]-naive,naive-v["uniform"],v["uniform"]-v["local"],v["local"]-v["mixed"]]


def planning(entries,trace):
    fees = "saved_global_class saved_tight_cuts saved_local saved_mixed".split()
    header = [*COST,"rows","cols","answer","answer_lower","answer_upper","forced_entries",
              "high","low","high_missing","low_present","mixed_row_lists","mixed_col_lists",*fees]
    totals = dict.fromkeys(fees,0)
    gains = totals.copy()
    exact = high = low = high_gap = low_hit = 0
    answer_mass = 0
    data = BytesIO()
    data.write(line(header))
    for i,f in enumerate(entries):
        q = f.work["mixed"]
        m = trace["mixed"][i]
        missing,present = f.defects("mixed",m)
        high += q.high
        low += q.low
        high_gap += missing
        low_hit += present
        stages = decomposition(f)
        need(min(stages)>=0 and sum(stages)+q.row+q.col==m["n"],"savings identity")
        for label,amount in zip(fees,stages,strict=True):
            totals[label] += amount
            gains[label] += int(amount>0)
        exact += int(f.lo==f.hi)
        answer_mass += m["answer"] if f.lo==f.hi else 0
        data.write(line([*f.cost.values(),m["rows"],m["cols"],m["answer"],f.lo,f.hi,f.forced,
                         q.high,q.low,missing,present,q.row_lists,q.col_lists,*stages]))
    return data.getvalue(),dict(savings=totals,improved=gains,determined_frames=exact,
        determined_answer=answer_mass,high=high,low=low,high_missing=high_gap,low_present=low_hit,
        fixed_edges=sum(f.forced for f in entries),forced_encounters=sum(x["forced_seen"] for x in trace["mixed"]))


def cpu(rc):
    return rc["user_us"]+rc["system_us"]


def processes(reports):
    fields = ["stage","position","arm","wall_ns","user_us","system_us","peak_bytes","minor","major",
              "r_read","c_read","implicit","words_bytes","fetched","phase_ns","outside_phase_ns",
              *CLOCKS,"max_lookup_cursor_bytes"]
    rows = [fields]
    for stage in ("trace","time"):
        for i,r in enumerate(reports[stage]["runs"]):
            totals,rc = r["totals"],r["process"]
            words = 8*sum(totals[k] for k in ("r_desc","r_data","c_desc","c_data"))
            rows.append([stage,i,r["arm"],r["wall_ns"],
                         *(rc[k] for k in ("user_us","system_us","peak_bytes","minor","major")),
                         totals["r_read"],totals["c_read"],totals["implicit"],words,r["fetched"],
                         r["phase_ns"],r["wall_ns"]-r["phase_ns"],*(totals[k] for k in CLOCKS),
                         r["max_lookup_cursor_bytes"]])
    return table(rows)


def work(d):
    return d["r_read"]+d["c_read"],d["r_fetched"]+d["c_fetched"]


def paired(trace,clocks,report):
    pairs,losses = BytesIO(),BytesIO()
    header = line(["round","frame","baseline","mixed_entries","other_entries","delta_entries",
                   "mixed_fetched","other_fetched","delta_bytes","mixed_phase_ns","other_phase_ns",
                   "delta_phase_ns",*("delta_"+k for k in CLOCKS)])
    for out in (pairs,losses):
        out.write(header)
    effects = []
    for leg,clock in enumerate(clocks):
        jobs = {r["arm"]:r for r in report["runs"][leg*5:leg*5+5]}
        a = jobs["mixed"]
        for arm in COMPARE:
            b = jobs[arm]
            reversals = changed = 0
            logical,physical,elapsed = [],[],[]
            for i,(x,y,u,v) in enumerate(zip(trace["mixed"],trace[arm],clock["mixed"],clock[arm],strict=True)):
                probes,fetched = work(x)
                other,bytes_other = work(y)
                dt = [h-j for h,j in zip(u,v,strict=True)]
                price = probes-other
                data = fetched-bytes_other
                time = sum(dt)
                logical.append(price)
                physical.append(data)
                elapsed.append(time)
                reversals += int(price<0 and data>0)
                changed += int(price<0 and time>0)
                row = line([leg,i,arm,probes,other,price,fetched,bytes_other,data,sum(u),sum(v),time,*dt])
                pairs.write(row)
                if max(price,data,time)>0:
                    losses.write(row)
            stats = dict(probes=signs(logical),fetched=signs(physical),phase_ns=signs(elapsed))
            need(stats==report["mixed_minus"][leg][arm],"paired frame signs")
            for k in ("probes","fetched","phase_ns"):
                need(stats[k]["delta"]==a[k]-b[k],"process-to-frame delta")
            effects.append(dict(round=leg,baseline=arm,signs=stats,
                fewer_entries_more_bytes=reversals,fewer_entries_more_ns=changed,
                added_wall_ns=a["wall_ns"]-b["wall_ns"],
                added_cpu_us=cpu(a["process"])-cpu(b["process"]),
                added_peak_bytes=a["process"]["peak_bytes"]-b["process"]["peak_bytes"]))
    return pairs.getvalue(),losses.getvalue(),effects


def agreement(clocks):
    need(len(clocks)==2,"paired orders")
    result = {}
    for arm in COMPARE:
        counts = dict(lower_both=0,higher_both=0,lower_then_higher=0,higher_then_lower=0,any_tie=0)
        for i in range(len(clocks[0][arm])):
            a,b = (sum(t["mixed"][i])-sum(t[arm][i]) for t in clocks)
            if a<0 and b<0:
                counts["lower_both"] += 1
            elif a>0 and b>0:
                counts["higher_both"] += 1
            elif a<0 and b>0:
                counts["lower_then_higher"] += 1
            elif a>0 and b<0:
                counts["higher_then_lower"] += 1
            else:
                counts["any_tie"] += 1
        result[arm] = counts
    return result


def signed_ns(value):
    return f"{value/1e9:+.9f}"


def ledger(stats,reports):
    plan = stats["planning"]
    totals = reports["hist"]["totals"]
    nr,k = totals["triples"],totals["predicates"]
    jobs = reports["time"]["runs"]
    hs = reports["hist"]["process"]
    prices = reports["trace"]["prices"]
    saving = plan["savings"]
    gains = plan["improved"]
    lines = [
        "# Whole-list prices and observed execution",
        "",
        f"Each of {k:,} predicate frames contributes one bag count for a three-edge alternating path. "
        f"The {nr:,} distinct edges yield a total of **{totals['answer']:,}** across predicates. "
        f"Mixed reads {prices['mixed']:,} original list entries ({100*prices['mixed']/nr:.4f}% of a full orientation). "
        f"The additional savings from two-sided cuts total **{saving['saved_mixed']:,} entries** "
        f"relative to local. The number of strictly improved frames is {gains['saved_mixed']:,}.",
        "",
        "## Where the logical savings come from",
        "",
        "| Added choice | Entries left | Entries saved at this step | Frames strictly better |",
        "| --- | ---: | ---: | ---: |",
        f"| Scan one full orientation | {nr:,} | — | — |",
    ]
    left = nr
    for label,description in [
        ("saved_global_class","Omit one degree class in the cheaper orientation"),
        ("saved_tight_cuts","Partition at tight cuts, keep one orientation per frame (uniform)"),
        ("saved_local","Choose orientation per interval (local)"),
        ("saved_mixed","Allow a one-defect corner (mixed)"),
    ]:
        left -= saving[label]
        lines.append(f"| {description} | {left:,} | {saving[label]:,} | {gains[label]:,} |")
    need(left==prices["mixed"],"decomposition")
    lines += [
        "",
        f"The margins fix {plan['fixed_edges']:,} edge occurrences via tight cuts. "
        f"Mixed encounters {plan['forced_encounters']:,} such entries inside paid lists, counting each direction separately. "
        f"The count of high rectangles missing one edge is {plan['high_missing']:,} of {plan['high']:,}. "
        f"The count of low rectangles containing one edge is {plan['low_present']:,} of {plan['low']:,}. "
        f"Mixed has zero list price in {reports['trace']['frames']['mixed_zero']:,} frames. "
        "Setup and marginal decoding still apply.",
        "",
        "## Observations in process order",
        "",
        "The same compressed reader and setup run in all arms. Requested bytes include entire sparse-reader refills. "
        "They exclude headers and degree streams. Implicit inverse slots add entries without payload. "
        "The whole-frame single-class price above is analytical.",
        "",
        "| Arm | Forward entries | Inverse slots | Implicit | Touched word bytes | Requested bytes | Peak lookup and cursors B |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for x in reports["trace"]["runs"]:
        v = x["totals"]
        words = 8*sum(v[key] for key in ("r_desc","r_data","c_desc","c_data"))
        lines.append(f"| {x['arm']} | {v['r_read']:,} | {v['c_read']:,} | {v['implicit']:,} | "
                     f"{words:,} | {x['fetched']:,} | {x['max_lookup_cursor_bytes']:,} |")
    lines += [
        "",
        "| Round | Arm | Frame phases s | Worker wall s | CPU s | Peak RSS B |",
        "| ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for j,x in enumerate(jobs):
        rc = x["process"]
        lines.append(f"| {j//5} | {x['arm']} | {x['phase_ns']/1e9:.9f} | {x['wall_ns']/1e9:.9f} | "
                     f"{cpu(rc)/1e6:.6f} | {rc['peak_bytes']:,} |")
    lines += [
        "",
        "## Mixed minus each comparator",
        "",
        "Positive deltas mean higher cost. The last two columns count frames where mixed reads fewer entries "
        "but requests more bytes or spends longer inside the five measured phases. Ties remain in the counts.",
        "",
        "| Round | Comparator | Δ entries | Δ requested B | Δ phase s | Δ wall s | Δ CPU s | "
        "Phase lower / equal / higher | More B despite fewer entries | Longer despite fewer entries |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for x in stats["effects"]:
        s = x["signs"]
        t = s["phase_ns"]
        lines.append(f"| {x['round']} | {x['baseline']} | {s['probes']['delta']:+,} | "
                     f"{s['fetched']['delta']:+,} | {signed_ns(t['delta'])} | "
                     f"{signed_ns(x['added_wall_ns'])} | {x['added_cpu_us']/1e6:+.6f} | "
                     f"{t['lower']:,} / {t['equal']:,} / {t['higher']:,} | "
                     f"{x['fewer_entries_more_bytes']:,} | {x['fewer_entries_more_ns']:,} |")
    lines += [
        "",
        "The next table compares the sign of each frame’s phase difference across the two orders. "
        "A tie in either order puts the frame in the final column.",
        "",
        "| Comparator | Lower twice | Higher twice | Lower then higher | Higher then lower | Any tie |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in COMPARE:
        counts = stats["agreement"][arm]
        need(sum(counts.values())==k,"paired coverage")
        lines.append(f"| {arm} | {counts['lower_both']:,} | {counts['higher_both']:,} | "
                     f"{counts['lower_then_higher']:,} | {counts['higher_then_lower']:,} | {counts['any_tie']:,} |")
    lines += [
        "",
        f"The separate histogram worker took {process(hs)/1e9:.9f} s wall and {cpu(hs)/1e6:.6f} s CPU, "
        f"with {hs['peak_bytes']:,} B peak RSS. The planning tape contains no planner clock. "
        "Admission and rehash costs are recorded separately. These process observations omit external planning "
        "and cannot establish a full pipeline speedup. The two orders share one machine, one graph and uncontrolled "
        "cache state. Mixed runs in the middle of both orders. Tiny frame intervals can be noise dominated.",
        "",
        "## Audit trail",
        "",
        f"Independent bounds from degrees alone coincide for {plan['determined_frames']:,} of {k:,} frames "
        f"({plan['determined_answer']:,} of the total answer). All observations reproduce the enrolled per-frame answers. "
        "The other answers still depend on the external reference or graph. "
        f"The number of supplied failed-stage commitments is {stats['failure_receipts']}. "
        "Unreported attempts cannot be ruled out.",
        "",
        "Read the [replay and measurement notes](METHODS.md) and [original source packet](../incidence-margin-source-01/README.md). "
        "Download [predicate costs](frames.tsv.gz), [worker totals](runs.tsv.gz), "
        "[all paired observations](pairs.tsv.gz), [strict losses](losses.tsv.gz) or the "
        "[exact integer summary](summary.json).",
    ]
    return ("\n".join(lines)+"\n").encode()


def render(meta,reports,entries,trace,clocks):
    frames,summary = planning(entries,trace)
    comparisons,losses,effects = paired(trace,clocks,reports["time"])
    stats = dict(planning=summary,effects=effects,agreement=agreement(clocks),stages=meta["stages"],reports=reports,
                 failure_receipts=len(meta["rejections"]))
    return {"frames.tsv":frames,"runs.tsv":processes(reports),"pairs.tsv":comparisons,
            "losses.tsv":losses,"summary.json":encode(stats),"README.md":ledger(stats,reports)}
