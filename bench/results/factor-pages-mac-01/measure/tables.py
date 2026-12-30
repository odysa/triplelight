"""Compact, exhaustive CSV tables derived only from the replayed observations."""
import csv


def emit(path,records):
    if not records:
        return
    with path.open("x",newline="") as dest:
        writer = csv.DictWriter(dest,fieldnames=list(records[0]),lineterminator="\n")
        writer.writeheader()
        for row in records:
            writer.writerow({k:format(v,".10g") if type(v) is float else v for k,v in row.items()})


def render(out,panels,paired,calls):
    observations,diagnoses,ratios = [],[],[]
    for panel in panels:
        gate = panel["diagnostic"]
        for arm in panel["arms"]:
            fixed = dict(case=panel["case"],api=panel["mode"],arm=arm["arm"],eligible=arm["arm"] in gate["allowed"],
                         matched=gate["matched"],credited="latency" in arm,reason=gate["reason"],
                         planned=arm["planned"],issued=arm["issued"],valid=arm["valid"],
                         bag_changes=arm["changed_bag"],order_changes=arm["changed_order"],
                         rss_bytes=arm.get("peak_rss_bytes"),scratch_bytes=arm.get("scratch_sampled_peak_bytes"),
                         worker_qps=arm.get("worker_lifetime_qps"),startup_ns=arm.get("startup_ns"))
            for period in ("all","first","repeat"):
                metrics = arm.get("latency",{}).get(period,{})
                timing = {clock+"_"+k:metrics.get(clock,{}).get(k)
                          for clock in ("api","wall")
                          for k in ("p50_ns","p95_ns","p99_ns","sum_ns","sequential_qps")}
                observations.append(dict(**fixed,period=period,n=metrics.get("api",{}).get("n",0),**timing))
    for x in calls:
        if x["block"]>=0:
            continue
        t = x.get("trace",{})
        counters = {k:t.get(k) for k in ("active","page_mode","page_first","page_runs","page_skipped",
                    "page_inner_ranges","page_allocations","page_rank_reads","page_rank_ids","page_merge_runs",
                    "page_merge_rows","page_merge_retired")}
        diagnoses.append(dict(slot=x["slot"],case=x["case"],api=x["mode"],arm=x["arm"],status=x["status"],
                              valid=x["valid"],error=x.get("error"),rows=x.get("rows"),order=x.get("order"),
                              bag=x.get("bag"),witness=" ".join(x.get("rank_witness",[])),**counters))
    for pair in paired:
        clocks = {clock+"_"+key:value for clock in ("api","wall") for key,value in pair[clock].items()}
        ratios.append(dict(case=pair["case"],api=pair["mode"],trial=pair["candidate"],control=pair["control"],
                           full_gate=pair["full_gate"],blocks=len(pair["parts"]),**clocks))
    emit(out/"arms.csv",observations)
    emit(out/"diagnostics.csv",diagnoses)
    emit(out/"contrasts.csv",ratios)
