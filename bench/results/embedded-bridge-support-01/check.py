"""Reconcile the captured work, including timeouts, against the prior two oracles."""
import csv
from pathlib import Path
import re
from statistics import median
from math import ceil

ROOT = Path(__file__).resolve().parent
FOCUS = ["multiple_bgps/" + k for k in ("151","435","144")]
FIRST = "entries=6465182 bytes=7906820"
SECOND = "entries=92420 bytes=236951"


def require(ok, info):
    if not ok:
        raise ValueError(info)


def read(path):
    with (ROOT/path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


refs = {r["key"]: r["answer"] for r in read("../embedded-star-groups-03/pivot1646.tsv")
        if r["panel"]=="audit" and r["state"]=="ok"}
require(len(refs)==29, "missing panel references")
hdt = dict(line.split() for line in
           (ROOT/"../embedded-star-groups-01/decoded.sha256").read_text().splitlines())


def check(label, keys, names, passes):
    modes = names if label=="batch" else [m+"-1024" for m in names]
    rows = read(label+".tsv")
    require(len(rows)==len(keys)*len(modes)*passes, label)
    for i,r in enumerate(rows):
        idx,pos = divmod(i,len(modes))
        trial,k = divmod(idx,len(keys))
        require((r["trial"],r["pos"],r["key"])==(str(trial),str(pos),keys[k]),r)
        require(r["mode"]==modes[(k+trial+pos)%len(modes)],r)
        require(0<int(r["peak"])<=1<<20 and r["spill"]=="0" and int(r["ns"])>0,r)
        if r["state"]=="ok":
            require(r["answer"]==refs[r["key"]],r)
        else:
            require(label in ("panel","batch") and r["state"]=="error" and r["answer"]=="-",r)

    for mode in modes:
        part = [r for r in rows if r["mode"]==mode]
        log = (ROOT/(label+mode+".err")).read_text()
        require("edges=1253567798" in log and "predicates=8604" in log and
                "sha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557" in log, mode)
        rss, = re.findall(r"(\d+)  maximum resident set size",log)
        layout = mode.split("-")[1]
        builds = re.findall(r"^measure (.*) ns=(\d+)$",log,re.M)
        require(len(builds)==2,mode)
        dense = "entries=4460243 bytes=9057579" if layout=="lift" else FIRST
        sparse = "entries=2760849 bytes=3408938" if layout in ("merge","probe") else SECOND
        for (s,ns),pair,shape,tail in zip(builds,[("106","31"),("19","625")],
                ["rows=6468378 edges=8531447","rows=2794107 edges=2807145"],[dense,sparse]):
            prefix = " ".join("http://www.wikidata.org/prop/direct/P"+p for p in pair)
            require(s.replace("exceptions=","entries=")==f"{prefix} {shape} {tail}" and int(ns)>0,s)
        events = iter(part)
        if layout=="choose":
            decisions=re.findall(r"^guard size=(\d+) support_scan=(true|false)$",log,re.M)
            require(decisions==[("9181487","true"),("453874","false"),
                                ("26740","false"),("666738","false")]*passes,decisions)
        active = []
        fail = None
        for line in log.splitlines():
            if line in ("bridge_corrections active","support merge active","weight probe active"):
                active.append(line)
            if " partial=" in line:
                require(fail is None,line)
                fail = line
            if not line.startswith("decode "):
                continue
            r = next(events)
            _,key,n,d,*_ = line.split()
            require(r["key"]==key and (int(d)==0 if mode.startswith("ids") else int(d)>=0),r)
            expect = ["bridge_corrections active"] if key in FOCUS or key.startswith("guard/") else []
            if layout=="merge":
                expect.append("support merge active")
            if r["state"]=="ok" and ((layout=="probe" and key in FOCUS[:2]) or (layout=="hybrid" and (key==FOCUS[0] or key.startswith("guard/"))) or (layout=="choose" and key==FOCUS[0])):
                expect.append("weight probe active")
            require(active==expect,(r,active))
            active = []
            if r["state"]=="ok":
                require(fail is None and n==refs[key].split(":")[0],r)
                if int(n)>0 and not mode.startswith("ids"):
                    require(int(d)>0,r)
            else:
                require(fail==f"{key} query timed out partial={n}", (fail,r))
                print("timeout",mode,r["trial"],key,n)
            fail = None
        require(not active and fail is None and next(events,None) is None,mode)
        elapsed = [int(r["ns"])/1e9 for r in part]
        build = sum(int(b[1]) for b in builds)/1e9
        ok = sum(r["state"]=="ok" for r in part)
        print(label,mode,ok,len(part),"seconds",round(sum(elapsed),4),
              "q/s",round(ok/sum(elapsed),3),"build",round(build,4),
              "including build",round(ok/(sum(elapsed)+build),3),
              "peak",max(int(r["peak"]) for r in part),"rss",rss)
        if label=="panel":
            observed = sorted(elapsed)
            print("all-attempt ms (nearest rank)",[round(1000*observed[ceil(q*len(observed))-1],2)
                                                 for q in (.50,.95,.99)])
        if label in ("reuse","choice"):
            for key in keys:
                values = [int(r["ns"])/1e6 for r in part if r["key"]==key]
                print(key,mode,"median ms",round(median(values),3),"all",values)
        if label=="steps":
            print(elapsed,"median",median(elapsed))
    if label in ("panel","batch"):
        by_mode = [{(r["trial"],r["key"]):int(r["ns"]) for r in rows
                    if r["mode"]==mode and r["state"]=="ok"} for mode in modes]
        a,b = by_mode
        print("lost",sorted(a.keys()-b.keys()),"gained",sorted(b.keys()-a.keys()))
        print("common seconds",[sum(d[k] for k in a.keys()&b.keys())/1e9 for d in by_mode])


for stage,layout in [("audit","merge"),("probe","probe"),("final","hybrid")]:
    check(stage,FOCUS,["audit-"+layout],1)
    digest = (ROOT/(stage+"-sha.log")).read_text().splitlines()
    require(digest==[k.split("/")[1]+" "+hdt[k] for k in FOCUS],stage)
check("steps",FOCUS[:1],["ids-lift","ids-control","ids-hybrid","decode-hybrid"],4)
check("panel",list(refs),["decode-lift","decode-hybrid"],2)
check("batch",FOCUS[:1],["decode-hybrid-1024","decode-hybrid-8192"],4)


def guard_check():
    keys = ["P27","P19","P106"]
    oracle = (ROOT/"guards-hdt.log").read_text().splitlines()
    decoded = (ROOT/"guards-iri.log").read_text().splitlines()
    require(len(oracle)==3 and decoded==oracle,"guard answers")
    groups = (ROOT/"guard-counts.tsv").read_text().splitlines()
    rows = read("extra.tsv")
    require(len(groups)==len(rows)==3,"guard coverage")
    log = (ROOT/"extraaudit-hybrid-1024.err").read_text()
    require(log.count("bridge_corrections active")==3 and log.count("weight probe active")==3 and FIRST in log and SECOND in log, "guard config")
    for k,line,digest,r in zip(keys,groups,oracle,rows):
        name,count,total = line.split()
        require(name==k and re.fullmatch(k+r" [a-f0-9]{64}",digest),k)
        require(r["key"]=="guard/"+k and r["mode"]=="audit-hybrid-1024" and r["state"]=="ok",r)
        require(r["answer"].split(":")[:2]==[count,total],r)
        require(f"decode guard/{k} {count} " in log and r["spill"]=="0",r)
        print("guard",k,count,total)


guard_check()

guards = {r["key"]:r["answer"] for r in read("extra.tsv")}
refs.update(guards)
check("reuse",list(guards),["decode-control","decode-hybrid"],4)
check("choice",FOCUS[:1]+list(guards),["decode-control","decode-hybrid","decode-choose"],3)
