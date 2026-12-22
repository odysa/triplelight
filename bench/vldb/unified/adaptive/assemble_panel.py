"""Compare construction strategies byte-for-byte on the same ranked SPO input."""
import argparse
from collections import defaultdict
import filecmp
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

import axis_panel
from disk_panel import sha
import join_model
import panel
from panel import require
import sweep_check
import sweep_panel as scans

VERSION="tl-direct-assembly-1"
PLANS=("Current","Ordinal","Wide","Fit")
CASES=(*scans.CASES,"many","span","hub","diagonal","boundary")
MASK=(1<<64)-1


def generated(name):
    if name=="many":
        for x in range(2):
            for p in range(32768):
                yield x,p*61,(p+x)%5
    elif name=="span":
        for i in range(262144):
            yield i*43,5,(i*0x9e3779b97f4a7c15)&MASK
    elif name=="hub":
        for i in range(262144):
            yield MASK,0,i
    elif name=="diagonal":
        for i in range(262144):
            yield i,0,i
    elif name=="boundary":
        for i in range(512):
            for p,b in enumerate((7,8,23,24,55,56,64)):
                yield i,p,(i*((1<<b)-1))//511
    else:
        raise ValueError("unregistered input")


def fixture(case,source,folder,guard):
    if case in scans.CASES:
        return scans.fixture(case,source,folder,guard)
    path=folder/"rows.bin"
    with path.open("xb") as output:
        prior=None
        for row in generated(case):
            require(prior is None or prior<row,"non-strict generated order")
            output.write(scans.TRIPLE.pack(*row))
            prior=row
    return path,dict(rows=path.stat().st_size//24,dump_sha256=sha(path))


def symbolic(source,image,layout):
    """Independent support count. Read only widths and sizes from the candidate."""
    groups=defaultdict(list)
    for x,p,y in join_model.triples(source):
        groups[p].append((x,y))
    reader=sweep_check.Reader(image)
    magic,parts,n=reader.take("<8sIQ")
    require(magic==b"TLTILE01" and len(groups)==parts and sum(map(len,groups.values()))==n,"shape")
    profile=[]
    for p,edges in sorted(groups.items()):
        key,m,a,c,t,b,_=reader.part(5 if layout=="bands" else 6)
        ids={x for x,y in edges}
        columns={y for x,y in edges}
        ranks=dict(zip(sorted(ids),range(len(ids)),strict=True))
        distinct=len({(ranks[x]>>b,y) for x,y in edges})
        require((key,m,a,c,t)==(p,len(edges),len(ids),len(columns),distinct),"support counts")
        width=(len(ids)-1).bit_length()+(max(columns)-min(columns)).bit_length()
        profile.append((m,a,c,t,(a+(1<<b)-1)>>b,width))
    require(reader.at+8==len(reader.data),"image extent")
    return profile


def expected(profile,plan):
    counts=[0]*4
    staged=[]
    for n,_,_,_,g,width in profile:
        if plan=="Ordinal" or width>64:
            kind=3
        elif plan=="Wide" or width>32:
            kind=2
        else:
            kind=int(width>16)
        counts[kind]+=n
        staged.append((n*(2,4,8,8)[kind],8*((g+63)//64)))
    total=sum(v for v,_ in staged)
    live=total
    peak=0
    for size,seen in staged:
        peak=max(peak,live+seen)
        live-=size
    return dict(slot_rows=counts,slot_bytes=total,scratch_peak=peak,
                seen_bytes=sum(s for _,s in staged),predicates=len(profile),
                **{key:sum(row[i] for row in profile)
                   for i,key in enumerate(("subjects","objects","segments","groups"),1)})


def schedule():
    for rev in (False,True):
        for plan in PLANS[::-1] if rev else PLANS:
            yield plan,rev


def capture(args):
    exe=args.binary.resolve(strict=True)
    source=args.input.resolve(strict=True)
    root=Path(__file__).resolve().parent
    files=[*root.rglob("*.rs"),*root.glob("*.py"),
           *(root.parent/(s+".rs") for s in ("contract","operations","permutations"))]
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"reserved space")
    guard()
    with tempfile.TemporaryDirectory(dir=source,prefix="place-") as tmp,args.ledger.open("x") as log:
        def save(**fields):
            print(json.dumps(fields,separators=(",",":")),file=log,flush=True)
        folder=Path(tmp)
        raw,data=fixture(args.case,source,folder,guard)
        require(1<=data["rows"]<=1_000_000,"training limit")
        save(format=VERSION,binary=sha(exe),boot=panel.boot(),
             revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),
             code={str(p.relative_to(root.parent)):sha(p) for p in sorted(files)},
             compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
             os=platform.system(),kernel=platform.release(),machine=platform.machine(),data=data,
             case=args.case,layout=args.layout,reserve_gib=args.reserve_gib,deadline=args.deadline)
        baseline=folder/"reference"
        for i,(plan,reverse) in enumerate(schedule()):
            output=baseline if i==0 else folder/str(i)
            action="sweep_build"+("" if plan=="Current" else "_"+plan)
            guard()
            result=panel.attempt(exe,raw,action,args.layout,args.deadline,[output],guard)
            info=dict(plan=plan,reverse=reverse,**result)
            if result["status"] or result["timeout"]:
                save(**info)
                raise RuntimeError("constructor failed")
            same=i==0 or filecmp.cmp(baseline,output,shallow=False)
            save(**info,image_sha256=sha(output),bytes=output.stat().st_size,identical=same)
            require(same,"different image")
            if i:
                output.unlink()
        profile=symbolic(raw,baseline,args.layout)
        save(complete=True,binary=sha(exe),boot=panel.boot(),image=sha(baseline),
             source=sha(raw),forecast={p:expected(profile,p) for p in PLANS[1:]})


def replay(path):
    head,*runs,end=axis_panel.records(path)
    n=head["data"]["rows"]
    require(head["format"]==VERSION and head["case"] in CASES and head["layout"] in scans.LAYOUTS
            and 0<n<=1_000_000 and head["deadline"]>0,"study")
    require(end["complete"] and end["binary"]==head["binary"] and end["boot"]==head["boot"]
            and end["source"]==head["data"]["dump_sha256"],"identity")
    results={}
    for (plan,rev),run in zip(schedule(),runs,strict=True):
        scans.valid(run)
        require((run["plan"],run["reverse"])==(plan,rev) and run["identical"] and
                run["image_sha256"]==end["image"],"different construction")
        *cost,record=run["events"]
        require(record["rows"]==n and record["replicas"]==0 and
                record["bytes"]==run["bytes"]==sum(record[k] for k in ("payload","framing","navigation"))
                and record["constructor_ns"]>0 and record["write_ns"]>0 and record["load_ns"]>0,
                "size or clock")
        require(cost==([] if plan=="Current" else [end["forecast"][plan]]),"construction counters")
        if cost:
            counters=cost[0]
            counts=counters["slot_rows"]
            require(sum(counts)==n and len(counts)==4 and min(counts)>=0 and
                    sum(k*m for k,m in zip(counts,[2,4,8,8]))==counters["slot_bytes"] and
                    0<counters["slot_bytes"]<=counters["scratch_peak"]<=
                    counters["slot_bytes"]+counters["seen_bytes"],"scratch")
            require(0<counters["predicates"]<=counters["groups"]<=counters["segments"]<=n and
                    counters["objects"]<=counters["segments"] and
                    counters["groups"]<=counters["subjects"]<=n,"supports")
        measurements=dict(ns=record["constructor_ns"],rss=run["rss"],
                          cpu_s=run["user_s"]+run["sys_s"],load_ns=record["load_ns"],write_ns=record["write_ns"])
        if not rev:
            results[plan]=dict(case=head["case"],layout=head["layout"],rows=n,
                               bytes=record["bytes"],plan=plan,runs=[],**(cost[0] if cost else {}))
        results[plan]["runs"].append(measurements)
    require(len({r["bytes"] for r in results.values()})==1,"output shape")
    for name in ("predicates","objects","subjects","groups","segments","seen_bytes"):
        require(len({results[p][name] for p in PLANS[1:]})==1,"different layout")
    require(results["Ordinal"]["slot_rows"]==[0,0,0,n] and
            results["Wide"]["slot_bytes"]==8*n and
            results["Wide"]["slot_rows"][3]==results["Fit"]["slot_rows"][3],"fallback")
    return list(results.values())


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger",type=Path)
    cli.add_argument("--replay",action="store_true")
    cli.add_argument("--input",type=Path)
    cli.add_argument("--binary",type=Path)
    cli.add_argument("--case",choices=CASES)
    cli.add_argument("--layout",choices=scans.LAYOUTS,default="anchors")
    cli.add_argument("--reserve-gib",type=int,default=15)
    cli.add_argument("--deadline",type=float,default=180)
    args=cli.parse_args()
    if not args.replay:
        if not all([args.input,args.binary,args.case]) or args.deadline<=0 or args.reserve_gib<0:
            cli.error("need input, binary, case and valid limits")
        capture(args)
    print(json.dumps(replay(args.ledger),indent=2))


if __name__=="__main__":
    main()
