"""Build receipt and cost tables from the checked metadata only."""
import csv
from io import StringIO
import bounds
from metadata import (COLUMNS, MODES, READERS, ROLES, STEP, VARIANTS, digest, labels,
                      need, packed)
from receipts import COSTS


def ratio(a,b):
    return f"{a/b:.8f}" if b else None


def tsv(rows):
    rows = iter(rows)
    first = next(rows)
    out = StringIO()
    writer = csv.writer(out,delimiter="\t",lineterminator="\n")
    writer.writerow(first)
    for r in (first,*rows):
        need(r.keys() == first.keys(), "table schema")
        writer.writerow("NA" if r[k] is None else r[k] for k in first)
    return out.getvalue().encode("ascii")


def streams(stages,indices):
    for stage,d in stages.items():
        for mode in MODES:
            wire = d["streams"][mode]
            n = wire["bytes"]
            yield dict(stage=stage,mode=mode,records_each=n//labels(mode),
                       record_bytes=labels(mode),bytes_each=n,bytes_both=2*n,
                       prefixes_each=len(wire["prefixes"]),prefix_step_bytes=STEP,tail_bytes=n%STEP,
                       stream_sha256=wire["sha256"],prefix_vector_sha256=digest(packed(wire["prefixes"])),
                       **{reader+"_receipt":indices[stage][reader+"-"+mode+".receipt"] for reader in READERS})


def workers(stages):
    for stage,d in stages.items():
        names = [reader+"-"+mode for mode in MODES for reader in READERS]
        names.extend(sorted(n for n in d["workers"] if n.startswith("reject-")))
        for name in names:
            e = d["workers"][name]
            bad = name.startswith("reject-")
            mode = name.split("-")[-1] if not bad else None
            fault = d["expected"]["faults"][name[7:]]["reason"] if bad else None
            logical = d["heaps"][mode] if name.startswith("seg-") else [None]*6
            yield dict(stage=stage,job=name,exit=e["exit"],expected_error=fault,wall_ns=e["wall_ns"],
                       stream_bytes=0 if bad else d["streams"][mode]["bytes"],
                       **{actor+"_"+k:e[actor][k] for actor in ("child","supervisor") for k in COSTS},
                       **dict(zip(("frames","heap_heads","seg_heap_bytes","s_reads","o_reads","e_reads"),
                                  logical, strict=True)))



def resources(stages):
    for stage,d in stages.items():
        regular = [(reader,[d["workers"][reader+"-"+m] for m in MODES]) for reader in READERS]
        if stage == "mini":
            regular.append(("rejections",[w for name,w in d["workers"].items() if name.startswith("reject-")]))
        for reader,rows in regular:
            sums = {actor+"_"+field:sum(item[actor][field] for item in rows)
                    for actor in ("child","supervisor") for field in COSTS if field!="rss_peak_bytes"}
            peaks = {actor+"_max_rss_bytes":max(item[actor]["rss_peak_bytes"] for item in rows)
                     for actor in ("child","supervisor")}
            total = sum(t["bytes"] for t in d["streams"].values()) if reader in READERS else 0
            yield dict(stage=stage,group=reader,transactions=len(rows),stream_bytes=total,
                       wall_ns=sum(t["wall_ns"] for t in rows),**sums,**peaks)


def populations(stages):
    for stage,d in stages.items():
        for role in ("s","o"):
            counts = d["roles"][role]
            fan = d["profiles"][role]["fan"]
            singleton = fan[0][1]
            reuse = d["profiles"][role]["reuse"]
            yield dict(stage=stage,role=role,**{k:counts[k] for k in ROLES},one_label=singleton,
                       multi_label=counts["keys"]-singleton,
                       role_incidences_per_triple=ratio(counts["pairs"],counts["triples"]),
                       degree_one_incidences=reuse["units"],
                       higher_degree_incidences=counts["pairs"]-reuse["units"],
                       adjacent_equal_lists=reuse["adjacent"],books_occupied=reuse["occupied"],
                       exact_book_hits=reuse["hits"],
                       adjacent_rate=ratio(reuse["adjacent"],counts["keys"]-1),
                       distinct_label_ordered_pairs=sum(n*k*(k-1) for k,n,m in fan))


def buckets(stages):
    for stage,d in stages.items():
        for role in ("s","o"):
            bins = d["profiles"][role]["fan"]
            lo = 1
            while lo <= bins[-1][0]:
                hi = 1 if lo == 1 else 2*(lo-1)
                group = [(k,n,m) for k,n,m in bins if lo <= k <= hi]
                yield dict(stage=stage,role=role,min_fanout=lo,max_fanout=hi,
                           keys=sum(n for k,n,m in group), incidences=sum(n*k for k,n,m in group),
                           triples=sum(m for k,n,m in group),
                           distinct_label_ordered_pairs=sum(n*k*(k-1) for k,n,m in group))
                lo = hi+1


def sharing(stages):
    for stage,d in stages.items():
        cross = bounds.overlap(d)
        s,o = (d["roles"][r] for r in ("s","o"))
        keys = s["keys"]+o["keys"]-cross["shared_keys"]
        count = s["pairs"]+o["pairs"]
        common = cross["shared_pairs"]
        yield dict(stage=stage,role_key_occurrences=s["keys"]+o["keys"],union_keys=keys,
                   s_only_keys=keys-o["keys"],o_only_keys=keys-s["keys"],
                   role_incidences=count,union_pairs=count-common,s_only_pairs=s["pairs"]-common,
                   o_only_pairs=o["pairs"]-common,**cross,
                   union_floor_from_keys=max(s["pairs"]+keys-s["keys"],o["pairs"]+keys-o["keys"]),
                   union_floor_from_fanout=count-cross["shared_pairs_ceiling"],
                   duplicate_fraction=ratio(common,count),
                   max_ordinal_bits_saved=common*(s["predicates"]-1).bit_length())


def label_caps(stages):
    for stage,d in stages.items():
        total = sum(r["pairs"] for r in d["roles"].values())
        for k in (1,2,4,8,16,32,64):
            h = bounds.removals(d,k)
            combined = sum(x["removed_cap"] for x in h.values())
            yield dict(stage=stage,k=k,**{role+"_"+name:value for role in ("s","o")
                                         for name,value in h[role].items()},
                       incidence_removal_ceiling=combined,
                       fraction_ceiling=ratio(combined,total),residual_floor=total-combined)


def charge_table(stages):
    for stage,d in stages.items():
        for role,names in (("s",VARIANTS),("o",VARIANTS),("joint",("separate","edit"))):
            for name in names:
                charge = d["profiles"][role]["size"][name]
                yield dict(stage=stage,role=role,model=name,header_bytes=128,
                           **{k:charge[k] for k in COLUMNS},
                           bytes_per_input_triple=ratio(charge["total_bytes"],d["roles"]["s"]["triples"]))


def layouts(d):
    prof = d["profiles"]
    n = d["roles"]["s"]["triples"]
    base = d["registration"]["inputs"]["coarse"][1]
    seg = d["registration"]["inputs"]["seg"][1]
    totals = {plan:sum(prof[r]["size"][plan]["total_bytes"] for r in ("s","o"))
              for plan in VARIANTS}
    for plan,ledger in prof["joint"]["size"].items():
        totals["joint_"+plan] = ledger["total_bytes"]
    for plan,charge in totals.items():
        yield dict(model=plan,additive_numeric_bytes=charge,delta_from_adaptive=charge-totals["adaptive"],
                   delta_from_book=charge-totals["book"],model_bytes_per_triple=ratio(charge,n),
                   coarse_plus_model=base+charge,combined_bytes_per_triple=ratio(base+charge,n),
                   combined_minus_seg=base+charge-seg)


def components(d):
    prof = d["profiles"]
    names = ("header","dir","key","micro","payload","table")
    def unpack(row):
        payload = (row["payload_bits"]+row["padding_bits"])//8
        return (128,row["dir_bytes"],row["key_bytes"],row["micro_bytes"],payload,row["table_bytes"])
    x,y = (unpack(prof[r]["size"]["adaptive"]) for r in ("s","o"))
    independent = tuple(a+b for a,b in zip(x,y,strict=True))
    separate,edit = (unpack(prof["joint"]["size"][k]) for k in ("separate","edit"))
    for name,a,b,c in zip(names+("total",),independent+(sum(independent),),
                          separate+(sum(separate),),edit+(sum(edit),),strict=True):
        yield dict(component=name,independent_adaptive=a,joint_separate=b,joint_edit=c,
                   joint_minus_independent=b-a,edit_minus_joint=c-b,edit_minus_independent=c-a)


def drop8(stages):
    for stage,d in stages.items():
        for role in ("s","o"):
            size = d["profiles"][role]["size"]
            before,after = size["adaptive"],size["drop8"]
            yield dict(stage=stage,role=role,order="triples" if role=="s" else "distinct_objects",
                       removed_keys=before["keys"]-after["keys"],
                       removed_incidences=before["pairs"]-after["pairs"],
                       remaining_incidences=after["pairs"],
                       removed_share=ratio(before["pairs"]-after["pairs"],before["pairs"]),
                       saved_bytes=before["total_bytes"]-after["total_bytes"],
                       max_added_membership_probes=8)


def moments(d,ref):
    env = {}
    for r in ("s","o"):
        stats = ref["roles"][r]
        operands = (stats["pairs"],d["profiles"][r]["reuse"]["units"],ref["triples"],
                    stats["max_local_degree"])
        env[r] = bounds.degree_envelope(*operands)
        low,high = bounds.equal_degree_mass(*operands)
        need(high == sum(value**2*count for value,count in env[r]),"degree envelope agreement")
        yield dict(shape=r+r,shared_incidences=stats["pairs"],bindings_floor=low,bindings_ceiling=high)
    common = d["profiles"]["joint"]["cross"]["both_pairs"]
    upper = bounds.common_product(env["s"],env["o"],common)
    yield dict(shape="so",shared_incidences=common,bindings_floor=common,bindings_ceiling=upper)


def build(stages,indices,prior):
    full = stages["real"]
    return {
        "streams.tsv":tsv(streams(stages,indices)),
        "workers.tsv":tsv(workers(stages)),
        "resources.tsv":tsv(resources(stages)),
        "population.tsv":tsv(populations(stages)),
        "fanout.tsv":tsv(buckets(stages)),
        "sharing.tsv":tsv(sharing(stages)),
        "label_caps.tsv":tsv(label_caps(stages)),
        "charges.tsv":tsv(charge_table(stages)),
        "layouts.tsv":tsv(layouts(full)),
        "components.tsv":tsv(components(full)),
        "drop8.tsv":tsv(drop8(stages)),
        "join_bounds.tsv":tsv(moments(full,prior)),
    }
