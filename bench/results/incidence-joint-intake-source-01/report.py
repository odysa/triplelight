"""Study-specific views with both directions of the crossing and explicit cost scopes."""
from collections import Counter

from archive import PROTOCOL,WRITERS,BUILD,BINARY
import identity as i
import payload
import spec as s
from strict import check,packed,sha


def table(header,rows):
    names = header.split()
    result = ["\t".join(names)]
    for row in rows:
        check(len(row)==len(names),"summary table width")
        result.append("\t".join(map(str,row)))
    return ("\n".join(result)+"\n").encode("ascii")


def crossed(values):
    a,b,c,d = values
    control,treatment = a+d,b+c
    return [a,b,b-a,d,c,c-d,(b-a)-(c-d),treatment-control,
            f"{treatment/control:.8f}" if control else "-"]


def residuals(values):
    """OLS for a constant plus a treatment indicator plus linear slot drift."""
    x = (-3,-1,1,3)
    trend10 = sum(a*b for a,b in zip(x,values,strict=True))
    errors = []
    for t,(label,elapsed) in enumerate(zip(s.ORDER,values,strict=True)):
        level2 = values[t]+values[3-t]
        fitted20 = 10*level2+x[t]*trend10
        errors.append([label,elapsed,level2,trend10,fitted20,20*elapsed-fitted20])
    residual = [r[-1] for r in errors]
    check(residual[0]+residual[3]==residual[1]+residual[2]==0
          and sum(a*b for a,b in zip(x,residual,strict=True))==0,"linear residual")
    return errors


def campaign(result):
    timings,storage,processes,stats = [],[],[],[]
    for entry in result["cells"]:
        item,after = entry["summary"],entry["release"]
        label,clocks = item["label"],item["clocks"]
        phase = clocks["phases"]["build"]
        p,report = clocks["peaks"],item["producer"]
        wall = item["wall_ns"]
        elapsed = phase["elapsed_ns"]
        timings.append([label,wall,f"{i.ROWS*10**9/wall:.3f}",elapsed,clocks["outside_phases_ns"],
                        report["wall_ns"],report["hdt_check_ns"],report["codes_ns"],report["preflight_ns"],
                        report["census_ns"],report["scatter_ns"],report["sort_ns"],report["emit_ns"],
                        after["admit_ns"],after["release_ns"]])
        for role in ("producer","writer"):
            proc = phase["usage"][role]
            processes.append([label,role,proc["exit"],proc["user_s"],proc["sys_s"],proc["rss_B"],
                              proc["done_ns"],p[role+"_rss_B"]])
        product = i.DICT_B+i.BYTES+(s.JOINT_B if label.endswith("B") else 0)
        storage.append([label,product,sum(v[0] for v in item["payload"].values()),phase["final_allocated_B"],
                        p["logical_B"],p["allocated_B"],p["transient_logical_B"],p["transient_allocated_B"],
                        p["scratch_logical_B"],p["codes_logical_B"],p["rss_sum_B"],p["importer_rss_B"],
                        phase["samples"],phase["whole_role_samples"],phase["maximum_gap_ns"],phase["min_free_B"],
                        item["disk"]["samples"],item["disk"]["max_gap_ns"],item["disk"]["min_free_B"]])
        stats.append(dict(wall_ns=wall,producer_ns=report["wall_ns"],writer_done_ns=phase["usage"]["writer"]["done_ns"],
                          sampled_rss_B=p["rss_sum_B"],writer_wait4_rss_B=clocks["wait4_maxrss_B"]["writer"],
                          peak_logical_B=p["logical_B"],peak_allocated_B=p["allocated_B"],product_B=product,
                          admit_ns=after["admit_ns"],release_ns=after["release_ns"]))
    contrasts = [[k,*crossed([v[k] for v in stats])] for k in stats[0]]
    return {
        "crossed.tsv":table("metric A0 B1 B1_minus_A0 A3 B2 B2_minus_A3 difference_of_deltas twice_mean_delta ratio_of_sums",contrasts),
        "residuals.tsv":table("slot wall_ns arm_mean_ns_x2 trend_per_slot_ns_x10 fitted_ns_x20 residual_ns_x20",
                              residuals([r[1] for r in timings])),
        "phases.tsv":table("slot wall_ns triples_per_s phase_ns outside_phase_ns producer_ns hdt_check_ns codes_ns nested_preflight_ns census_ns scatter_ns sort_ns emit_ns admit_ns release_ns",timings),
        "processes.tsv":table("slot worker exit user_s sys_s wait4_rss_B done_ns sampled_rss_B",processes),
        "storage.tsv":table("slot product_B final_logical_B final_allocated_B peak_logical_B peak_allocated_B transient_logical_B transient_allocated_B scratch_logical_B codes_logical_B sampled_rss_B importer_rss_B samples all_roles max_gap_ns min_free_B outer_samples outer_max_gap_ns outer_min_free_B",storage)
    }


def incidence(raw):
    groups = ("single_column","multiple_columns_single_row","multiple_rows_and_columns","all")
    rows = {g:Counter() for g in groups}
    for r in payload.stats_rows(raw):
        group = groups[0] if r["col_classes"]==1 else groups[1] if r["row_classes"]==1 else groups[2]
        for where in (group,"all"):
            dst = rows[where]
            dst.update({k:r[k] for k in ("edges","objects","cells","visits","skipped")})
            dst["frames"] += 1
            for k in ("bitmap","counters","workspace"):
                dst[k] = max(dst[k],r[k])
    fields = "frames edges objects cells visits skipped bitmap counters workspace"
    return table("class frames edges objects cells visits skipped peak_bitmap_B peak_counters_B peak_workspace_B",
                 [[k,*(v[name] for name in fields.split())] for k,v in rows.items()])


def summary(kit,book,result):
    sample = result["cells"][1]["summary"]["stats"]
    receipts = []
    for cell in result["cells"]:
        summary,verified = cell["summary"],cell["release"]
        receipts.append(dict(label=summary["label"],record=summary["record"],verified=verified["verified"],
                             accepted=sha(packed(verified)),writer=summary["writer"]))
    return dict(source=kit,plan=book["plan"],closed=book["closed"],protocol=PROTOCOL,revision=WRITERS,
                compiler_ledger=BUILD,control=s.GUARD,binaries=s.BIN,treatment=BINARY,
                triples=i.ROWS,order=result["order"],pairs=result["pairs"],stats=sample,receipts=receipts,
                logical_product_B=result["logical_product_B"],prior=s.AUTH,products=s.KNOWN,
                joint=s.JOINT,joint_bytes=s.JOINT_B)


def overview(kit,book,result):
    sums = [0,0]
    pairs = []
    for pair in result["pairs"]:
        a,b = pair["a_ns"],pair["b_ns"]
        delta = b-a
        sums[0] += a
        sums[1] += b
        pairs.append(f'| {pair["control"]} / {pair["fused"]} | {a/1e9:.6f} | {b/1e9:.6f} | {delta/1e9:+.6f} | {b/a:.6f} |')
    a,b = sums
    p = result["logical_product_B"]
    stats = result["cells"][1]["summary"]["stats"]
    g = stats["totals"]
    raw = f"""# Adding a joint-degree table to HDT ingestion

All four assigned builds completed. The control A consumed the approved HDT over the pipe and emitted the dictionary and TLCRS001. The fused writer B also emitted TLJDM001. Both B runs produced the same table and diagnostic rows. In both arms every byte commitment for the dictionary and the numeric relation matched the historical controls. The experiment used 1,253,567,798 triples and 8,604 predicate frames.

| Pair in control / fused order | A seconds | B seconds | B minus A seconds | B / A |
|---|---:|---:|---:|---:|
{chr(10).join(pairs)}
| Mean over the two runs | {a/2e9:.6f} | {b/2e9:.6f} | {(b-a)/2e9:+.6f} | {b/a:.6f} |

A ratio above one is a slowdown. The final ratio divides the two mean wall times. Construction includes the feeder, importer, writer, flushes and monitor. Post-run authentication and reclamation are separate. ABBA balances an additive linear slot drift. Curvature, carryover, file-cache state and unrelated host activity remain possible. There are two paired observations. They describe this run and cannot establish a population effect.

The logical products require **{p["control"]:,} bytes** for A and **{p["fused"]:,} bytes** for B. The increment is {s.JOINT_B:,} bytes ({100*s.JOINT_B/p["control"]:.4f}% of the control). These sizes exclude the source HDT, map receipt, diagnostic and temporary space. The original payloads were removed after admission.

B recorded {g["cells"]:,} occupied cells. Reconstructing a pivot row from known column masses or resolving a single-column frame avoided {g["skipped"]:,} explicit degree-pair lookups and left {g["visits"]:,} lookups. All input triples still pass through the writer. The counter describes the additional histogram computation. It cannot estimate physical I/O.

## Evidence

* [Each assignment](phases.tsv), [worker resources](processes.tsv) and [sampled peaks](storage.tsv) retain chronological order. Importer and producer overlap. The preflight clock is nested in the code handoff.
* [Signed differences](crossed.tsv) include both directions. [Linear fit and residuals](residuals.tsv) retain the exact scaled integers for all four slots. The [method](../incidence-joint-intake-source-01/METHODS.md) gives the equations and limits.
* [Frame accounting](incidence.tsv) groups both treatments' identical [diagnostic file](stats.tsv.gz). The [receipt projection](records.json) and original numeric traces reconstruct the closed commitment. [Summary](summary.json) includes all source and build anchors. The [failed development builds](../incidence-joint-intake-source-01/history/attempts.json) precede the campaign.
* Compare the [earlier numeric verification](../incidence-coarse-01/README.md), [original pipe experiment](../incidence-intake-01/README.md) and [source and replay instructions](../incidence-joint-intake-source-01/README.md). Those experiments had different questions. No prior timing is used as a control here.

## Verify

Use a trusted SHA-256 of this directory's SHA256SUMS as PPIN. Run from the source sibling with CPython 3.12 or 3.14.

~~~sh
python3.12 -IBS -Werror release.py --pin {kit} replay ../incidence-joint-intake-01 "$PPIN"
~~~

The private plan commitment is \x60{book["plan"]}\x60 and the private close commitment is \x60{book["closed"]}\x60. Independently retain both. Public replay reconstructs the exact private close bytes and repeats the sample, work and summary checks. Host paths and inode data stay private. An optional independently held TLJDM001 supports a fresh cell and pivot audit. Authenticating the removed files again requires another build.
"""
    return raw.encode("utf-8")


def documents(kit,book,result,stats):
    return campaign(result)|{"incidence.tsv":incidence(stats),"README.md":overview(kit,book,result),
                             "summary.json":packed(summary(kit,book,result))}
