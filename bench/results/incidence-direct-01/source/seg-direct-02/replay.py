"""Replay small direct-build receipts offline. Does not open any HDT, image or V5 file."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import contract as c
import meter as m
import run
from contract import digest,encode,need,parse,pinned,small


def check_stage(root,name,cmds):
    raw=small(root/(name+".json"))
    item=parse(raw)
    first=parse(small(root/(name+".start")))
    c.verify_fixed(item,{k:v for k,v in first.items() if k!="children"},"phase start")
    need(first["children"]=={} and "failure" not in item and item["commands"]==cmds,
         "changed phase "+name)
    need(item["start"]<item["end"],"phase interval")
    need(set(item["children"])=={x for x,_ in cmds},"missing child")
    for v in item["children"].values():
        need(v["rc"]==0 and v["peak_rss"]>0 and
             item["start"]<=v["spawned"]<=v["reaped"]<=item["end"],"child failure")
    for k in ("before","after"):
        m.clean(item[k])
    space=item["space"]
    need(space["min_free"]>=c.FLOOR and space["samples"]>=2,"free-space floor")
    rows=[parse(line) for line in small(root/(name+".samples"),16<<20).splitlines()]
    need(2<=len(rows)<=space["samples"] and rows[0]["at"]<=item["start"]
         and rows[-1]["at"]>=item["end"],"sample interval")
    prev=None
    for row in rows:
        need(prev is None or prev<row["at"],"disk timeline")
        prev=row["at"]
        need(m.sufficient(row["free"],row["credit"]) and row["free"]>=space["min_free"],
             "remaining disk")
        for key,values in row["usage"].items():
            need(all(0<=a<=b for a,b in zip(values,space["peaks"][key],strict=True)),"disk peak")
    return item


def review(root,plan_pin,final_pin):
    final=parse(pinned(root/"final.json",final_pin))
    plan=parse(pinned(root/"plan.json",plan_pin))
    need(final["plan"]==plan_pin and plan["metadata"]["software"]==run.software(),"plan pin")
    for name,pin in final["files"].items():
        need(name==Path(name).name,"nonlocal evidence")
        need(digest(small(root/name,16<<20))==pin,"changed evidence "+name)
    if final["status"]!="complete":
        raise ValueError("retained failure in "+final["stage"]+" "+final.get("error","unknown"))
    c.verify_fixed(plan,dict(version=c.VERSION,guard=c.FLOOR,physical=c.PAYLOAD,
                   start_free=c.START_FREE,expected=c.whole,source_revision=c.pins["stock_revision"],
                   dictionary_kit=c.CODEMAP,feed_kit=c.HDT_FEED),"configuration")
    need(final["files"]["plan.json"]==plan_pin and plan["metadata"]["patch"]==c.PATCH and
         plan["metadata"]["hdt_pin"]==c.source["hdt_sha256"],"build sources")
    need(final["stage"]=="done" and final["before"]["free"]>=c.START_FREE
         and final["after"]["free"]>=c.FLOOR,"host admission")
    m.clean(final["cgroup"])
    m.clean(final["end_group"])
    cmd=run.commands(plan,Path(plan["metadata"]["kit"]))
    wanted={"plan.json","published.json","artifacts.json","predicates.json","codes.json"}
    records={}
    for name,jobs in cmd.items():
        wanted.update(name+ext for ext in (".samples",".json",".start"))
        wanted.update(label+".stderr" for label,_ in jobs)
        wanted.add(jobs[-1][0]+".stdout")
        records[name]=check_stage(root,name,jobs)
    need(wanted==set(final["files"]),"incomplete sealed ledger")
    series=list(records.values())
    need(all(a["end"]<=b["start"] for a,b in zip(series,series[1:])),"overlapping phases")
    publish=parse(small(root/"published.json"))
    start=records["map"]["start"]
    end=publish["synced"]
    need([*cmd]==["map","build","inspect","PSO","POS"] and publish["writer_reaped"]==
         records["build"]["end"]<=end<=records["inspect"]["start"],"publication boundary")
    run_stats=c.dictionary_log(small(root/"dictionary.stdout",0),small(root/"dictionary.stderr",128))
    for file in ("writer.stdout","hash-PSO.stderr","hash-POS.stderr"):
        need(small(root/file)==b"","unexpected output")
    codes=small(root/"codes.json",65536)
    receipt=c.dictionary(codes)
    producer=c.numeric(small(root/"producer.stderr",4096),codes)
    c.image(small(root/"writer.stderr"),"build")
    c.image(small(root/"check.stderr"),"check")
    ranges=c.parts(small(root/"check.stdout",4<<20),parse(small(root/"predicates.json")))
    for order in ("PSO","POS"):
        c.image(small(root/f"read-{order}.stderr"),"read",order)
        c.stream(small(root/f"hash-{order}.stdout"),order)
    physical=parse(small(root/"artifacts.json"))
    expected={"map/dictionary.unified":(c.DICT,c.source["dictionary_sha256"]),
              "map/codes.u64le":(c.CODES,receipt["codes_sha256"]),
              "image.seg":(c.SEG,c.whole["stock_seg_sha256"])}
    need(set(expected)==set(physical),"payload inventory")
    for name,(size,pin) in expected.items():
        c.verify_fixed(physical[name],dict(bytes=size,sha256=pin),"physical payload")
        need(physical[name]["allocated"]>0,"allocation")
    need(records["build"]["space"]["peaks"]["total"][0]>=c.PAYLOAD,"missing data footprint")
    measured=series[:2]
    peaks={k:[max(r["space"]["peaks"][k][i] for r in measured) for i in (0,1)]
           for k in measured[0]["space"]["peaks"]}
    usage={name:v for item in measured for name,v in item["children"].items()}
    return dict(rows=c.N,durable_ns=end-start,triples_per_s=c.N*1e9/(end-start),
                phases_ns={name:v["end"]-v["start"] for name,v in records.items()},
                retained_bytes=c.RETAINED,retained_bytes_per_triple=c.RETAINED/c.N,
                map_work_bytes=c.CODES,peak_work_logical_allocated=peaks,
                process_peak_rss={name:v["peak_rss"] for name,v in usage.items()},
                cumulative_cgroup_peak_at_build_end=records["build"]["after"]["peak"],
                final_cgroup_peak=final["end_group"]["peak"],
                child_cpu_s=sum(v["user_s"]+v["system_s"] for v in usage.values()),
                min_free=min(r["space"]["min_free"] for r in measured),
                max_sampling_gap_ns=max(r["space"]["max_gap_ns"] for r in measured),
                sampled_races=sum(r["space"]["races"] for r in measured),
                partitions=ranges,dictionary_runs=run_stats,producer=producer,plan=plan_pin,final=final_pin)


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("packet",type=Path)
    a.add_argument("plan_sha")
    a.add_argument("final_sha")
    z=a.parse_args()
    sys.stdout.buffer.write(encode(review(z.packet,z.plan_sha,z.final_sha)))
