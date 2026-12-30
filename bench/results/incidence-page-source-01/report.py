"""Report the adverse cases as well as the savings."""
from collections import Counter

import delta
from release import need


def cohorts(trial,trace,n):
    columns={arm:(trace[key+".tsv"],trial.base.check.FIELDS if arm=="raw" else trial.check.HEAD)
             for key,arm in trial.schedule("trace")}
    groups={k:Counter() for k in ("none","one","multiple","all")}
    choices=Counter()
    for g in delta.combine(columns,n):
        p=g["page"]
        name=("none","one","multiple")[min(p["active"],2)]
        choices[p["choice"]]+=1
        for h in (groups[name],groups["all"]):
            h["n"]+=1
            h["cross"]+=p["cross"]
            h["saved"]+=p["metadata_bytes"]+p["selected_bytes"]-p["bytes"]
            h["more_entries"]+=p["r_read"]+p["c_read"]>g["mixed"]["r_read"]+g["mixed"]["c_read"]
            h["corner_choices"]+=p["choice"] in (6,7)
            h["narrow"]+=p["bytes"]<p["rank_bytes"]
            for a,d in g.items():
                amount=d["r_fetched"]+d["c_fetched"] if a=="raw" else d["bytes"]
                h[a]+=amount
                h[a+"_lower"]+=p["bytes"]<amount
                h[a+"_higher"]+=p["bytes"]>amount
    return groups,choices


def pairs(reports):
    rows=["stage round control measure lower equal higher delta".split()]
    for name,report in reports.items():
        for i,round_ in enumerate(report["page_minus"],1):
            for arm,stats in sorted(round_.items()):
                for metric,c in sorted(stats.items()):
                    rows.append((name,i,arm,metric,c["lower"],c["equal"],c["higher"],c["delta"]))
    return b"".join(map(delta.line,rows))


def table(reports):
    rows=[("stage job entries bytes selected_bytes metadata_bytes reused_bytes shared_blocks "
           "cross_blocks wall_ns phase_ns margin_ns setup_ns row_ns col_ns finish_ns "
           "cpu_us peak_rss peak_arrays minor major").split()]
    for name,r in reports.items():
        for run in r["runs"]:
            t=run["totals"]
            proc=run["process"]
            selected=t.get("selected_bytes",run["fetched"])
            metadata=t.get("metadata_bytes",0)
            rows.append((name,run["key"],run["probes"],run["fetched"],selected,metadata,
                         selected+metadata-run["fetched"],t.get("shared","NA"),t.get("cross","NA"),
                         run["wall_ns"],run["phase_ns"],*[t[k] for k in delta.CLOCKS],
                         proc["user_us"]+proc["system_us"],proc["peak_bytes"],run["peak_arrays"],
                         proc["minor"],proc["major"]))
    return b"".join(map(delta.line,rows))


def render(trial,meta,trace,reports,n=8604):
    groups,choices=cohorts(trial,trace,n)
    total=groups["all"]
    need(total["n"]==n,"frame count")
    rows=[
        "# Charging whole-list joins for the blocks they fetch",
        "",
        f"All seven trace arms and both timing rounds matched the companion controls for {n:,} predicates. "
        f"The page plan requested **{total['page']:,} bytes** for its F/V block bank. "
        f"The planned mixed rule used {total['mixed']:,}, the same rule without page planning used "
        f"{total['direct']:,} and the original executable used {total['raw']:,}.",
        "",
        f"The page arm read more posting entries than mixed in {total['more_entries']:,} frames. "
        f"Versus direct it requested more bytes in {total['direct_higher']:,} frames. "
        f"Versus the original it requested more in {total['raw_higher']:,}.",
        "",
        "## Trace totals",
        "",
        "| Arm | Entries | Requested bytes | Planner bytes | Peak RSS in bytes |",
        "|---|---:|---:|---:|---:|"]
    for run in reports["trace"]["runs"]:
        a=run["arm"]
        need(total[a]==run["fetched"],"trace bill")
        rows.append(f"| {a} | {run['probes']:,} | {run['fetched']:,} | "
                    f"{run['totals'].get('metadata_bytes',0):,} | {run['process']['peak_bytes']:,} |")
    rows+=["",
        "The bank reads file-aligned 4 KiB windows, clips the final one at EOF and counts each window "
        "once per predicate. Metadata bytes are included in requested bytes. "
        f"Metadata and execution reused {total['saved']:,} bytes. "
        f"Forward and inverse lists shared {total['cross']:,} selected windows. "
        "The original executable uses smaller region-relative reads at boundaries. Headers and S/E margin "
        "traffic are excluded from these F/V bytes. Worker wall clocks include them. "
        "These are application requests. Physical disk I/O was not measured.",
        "",
        "## Where the optimization applies",
        "",
        "| Free pieces | Frames | Page bytes | Mixed bytes | Fewer than mixed | Fewer than rank |",
        "|---|---:|---:|---:|---:|---:|"]
    for group,h in groups.items():
        rows.append(f"| {group} | {h['n']:,} | {h['page']:,} | {h['mixed']:,} | "
                    f"{h['mixed_lower']:,} | {h['narrow']:,} |")
    rows+=["",
        "Free pieces here have positive cost under the best local single orientation. With one such piece "
        "the page arm prices every registered canonical class omission and strict-drop unit-slack corner "
        "for the observed page layout. With several it varies just the largest such piece, holding the others "
        "at local, and includes the uniform and mixed alternatives. A global optimum across pieces is unproved. "
        "Data-dependent widths, incidental fragments, alternative encodings and adaptive plans further limit "
        "the scope of optimality. No optimal running-time claim follows.",
        "",
        "Choices include "+", ".join(f"{choices[i]:,} {label}" for i,label in enumerate(
            ("uniform","local","mixed","row","column","high","low"),1))+".",
        "",
        "## Separate timing rounds",
        "",
        "| Position | Worker ms | Measured phases ms | Setup ms | CPU ms | Peak RSS in bytes |",
        "|---|---:|---:|---:|---:|---:|"]
    for run in reports["time"]["runs"]:
        p=run["process"]
        rows.append(f"| {run['key']} | {run['wall_ns']/1e6:.3f} | {run['phase_ns']/1e6:.3f} | "
                    f"{run['totals']['setup_ns']/1e6:.3f} | {(p['user_us']+p['system_us'])/1e3:.3f} | "
                    f"{p['peak_bytes']:,} |")
    rows+=["",
        "Times are from isolated worker processes in forward then reverse order. "
        "Admission hashing ran separately. Polling can add about 20 ms per process. "
        "The cache state is uncontrolled. No cold-cache speedup or significance estimate is inferred. "
        "The operation is one degree-weighted count per predicate, outside a SPARQL endpoint.",
        "",
        "## Audit and limitations",
        "",
        f"The receipt lists {len(meta['failed'])} supplied failed attempts by stage, error class and inventory. "
        "Private partial output remains with the collector. A detached receipt cannot establish that no attempt was omitted. "
        "The synthetic panel saw 4,608,000 bytes under page alignment against just 208,056 in the original. "
        "That regression motivates keeping the raw control.",
        "",
        "The run table gives phase and resource totals. The paired table reports page minus each control, "
        "including ties and adverse signs. The source packet reconstructs every committed trace row and clock "
        "from the companion margin packet, the two compressed projections and scalar receipts. "
        "The original worker checked each forecast against actual block membership at runtime. "
        "The archived counters cannot reconstruct that membership independently.",
        "",
        "Use the [source and replay guide](../incidence-page-source-01/README.md) with the separately "
        "authenticated [margin evidence](../incidence-margin-01/README.md).",
        ""]
    return {"README.md":"\n".join(rows).encode(),"runs.tsv":table(reports),"pairs.tsv":pairs(reports)}
