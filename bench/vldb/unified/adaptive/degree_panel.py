"""Cross-check two-pattern counts, projected read traffic and overlap bounds."""
import argparse
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile

import axis_check
import axis_panel
import degree_check
import natural_check
import disk_panel as disk
import page_check
import panel
import position_check as position
import occurrence_check as occurrence
from panel import require

ROOT=Path(__file__).resolve().parent
VERSION="tl-degree-join-1"
POSITION="tl-degree-join-2"
REPAIR="tl-degree-join-3"
DIRECT="tl-degree-join-4"
JOINT="tl-degree-join-5"
NATURAL="tl-degree-join-6"
COMPARE=("rows","infer","natural")
LAYOUTS=("auto","pooled","strict")
RUNS=tuple(f"runs{i}" for i in (1,2,4,8,16,32))
PROBES=("gap","diagonal","rectangle",*RUNS)


def fixture(path,kind):
    with path.open("xb") as out:
        if kind in RUNS:
            width=int(kind[4:])
            count=64//width
            for block in range(256):
                for i in range(64):
                    j=(i%count)*width+i//count
                    for k in (0,1):
                        out.write(struct.pack("<3Q",64*block+i,13,(128*block+2*j+k)*65537))
        elif kind=="rectangle":
            for i in range(16_384):
                for j in range(4):
                    out.write(struct.pack("<3Q",2*i+1,13,j))
        else:
            for i in range(65_537):
                obj=i if kind=="diagonal" else (1<<64)-1-2*i
                out.write(struct.pack("<3Q",i,13,obj))
    return dict(pattern=kind,rows=path.stat().st_size//24,dump_sha256=disk.sha(path),oracle=True)


def packet(header):
    for case in header["data"]:
        for layout in header["arms"]:
            for task in ("build",*header["modes"]):
                yield case,layout,task


def measure(args):
    source=args.input.resolve(strict=True)
    exe=args.binary.resolve(strict=True)
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"disk reserve")

    def attempt(path,arm,parameter,*extra):
        guard()
        return panel.attempt(exe,path,arm,parameter,args.deadline,extra,guard)

    with args.ledger.open("x") as out,tempfile.TemporaryDirectory(dir=source,prefix="degree-") as tmp:
        def save(row):
            print(json.dumps(row,separators=(",",":")),file=out,flush=True)
        tmp=Path(tmp)
        guard()
        paths,meta=disk.inputs(argparse.Namespace(input=source,oracle_limit=1_000_000,
                                                  cases=[c for c in args.cases if c not in PROBES]),tmp)
        for case in args.cases:
            if case in PROBES:
                paths[case]=tmp/(case+".bin")
                meta[case]=fixture(paths[case],case)
            require(meta[case]["oracle"] and meta[case]["rows"]>args.cap,"requires bounded tree")
            meta[case]["answers"]=list(degree_check.answers(paths[case]))
        files=[*ROOT.rglob("*.rs"),*ROOT.glob("*.py"),
               *(ROOT.parent/(f+".rs") for f in ["contract","operations","permutations"])]
        k=args.cap
        head=dict(format=NATURAL if args.natural else JOINT if args.joint else DIRECT if args.occurrences else REPAIR if args.repaired else POSITION if args.positions else VERSION,binary=disk.sha(exe),cap=k,data=meta,
                  boot=panel.boot(),os=platform.system(),kernel=platform.release(),machine=platform.machine(),
                  revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                  compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                  code={str(p.relative_to(ROOT.parent)):disk.sha(p) for p in sorted(files)},
                  arms=axis_panel.PAIRED if args.joint or args.natural else axis_panel.OWN if args.occurrences else axis_panel.PATCH if args.repaired else axis_panel.MAP if args.positions else LAYOUTS,modes=COMPARE if args.natural else degree_check.MODES,deadline=args.deadline,reserve_gib=args.reserve_gib)
        save(head)
        image,spill,trace=(tmp/name for name in ("image","spill","queries"))
        for case,arm,task in packet(head):
            raw=paths[case]
            n=meta[case]["rows"]
            truth=meta[case]["answers"]
            row=dict(case=case,layout=arm,k=k,task=task)
            try:
                if task=="build":
                    print(case,k,arm,flush=True)
                    trace.write_bytes(b"".join(struct.pack("<3Q",*q["predicates"],q["bits"]) for q in truth))
                    row.update(attempt(raw,"stream",f"{arm}{k}",spill,image))
                    require(row["status"]==0,"build failed")
                    _,limit=axis_panel.context(arm)
                    row.update(image_sha256=disk.sha(image),length=image.stat().st_size,
                               scratch_length=spill.stat().st_size)
                    if not limit:
                        row["baseline"]=page_check.validate(raw,image,n,k,mode="auto")
                    tree=degree_check.Tree()
                    if arm in position.ALL:
                        if arm==position.DIRECT:
                            reference=[]
                        paired=(args.joint or args.natural) and (arm==position.DIRECT or arm in position.JOINT)
                        row["audit"],_,row["positions"]=position.audit(
                            raw,image,n,k,arm,[],tree.observe,reference if paired else None,tree.capture if args.natural else None)
                    else:
                        row["audit"],_=axis_check.audit(image,n,k,limit,[],arm in axis_panel.FEES,
                                                        axis_panel.FEES.get(arm),tree.observe)
                    row["plans"]=list(tree.forecast(truth,k,args.natural))
                else:
                    row.update(attempt(image,"degree_"+task,k,trace))
                    if task==head["modes"][-1]:
                        row["image_sha256"]=disk.sha(image)
                        image.unlink()
                        spill.unlink()
                require(row["status"]==0 and not row["timeout"],"diagnostic failed")
            except Exception as error:
                row["error"]=str(error)
                save(row)
                raise
            save(row)
        save(dict(complete=True,binary=disk.sha(exe),boot=panel.boot(),
                  data={c:disk.sha(p) for c,p in paths.items()}))


def check(event,index,truth,mode,plan):
    require(event["sample"]==index and all(event[k]==v for k,v in truth.items()),"answer")
    for field,expected in plan["by_mode"]["infer" if mode=="natural" else mode].items():
        require(event[field]==expected,f"{mode} sample {index} {field} got {event[field]} expected {expected}")
    require(event["bytes"]==event["images"]+event["directory"] and
            event["reads"]>=event["seeks"]>0 and event["axis_rejected"]==0,"meter")
    mass=sum(truth["rows"])
    if mode=="rows":
        require(event["materialized"]>0 and event["decoded"]>=mass and
                event["peak_pairs"]==event["matrix_rows"]==0,"run control")
    else:
        require(event["decoded"]==event["materialized"]==0 and
                event["descriptor_rows"]+event["owner_rows"]+event["matrix_rows"]==mass,"mass accounting")
        if mode!="once":
            require(event["peak_pairs"]<=plan["bound"],"retained degree bound")
            require(event["peak_heads"]<=plan["heads"],"frontier bound")
            require(event["peak_axis_bytes"]<=8*plan["labels"],"retained label bound")
            require(event["peak_slots"]<=plan["bound"]+plan["labels"]+plan["heads"],"slot bound")


def compare(modes):
    for small,large in [("separate","rows"),("overlap","separate"),("once","overlap"),("infer","overlap")]:
        for a,b in zip(modes[small],modes[large],strict=True):
            for field in ("bytes","seeks","leaves","axis_pages"):
                require(a[field]<=b[field],f"{field} regression in {small} vs {large}")


def replay(path):
    head,*rows,footer=map(json.loads,Path(path).read_text().splitlines())
    arms={VERSION:list(LAYOUTS),POSITION:axis_panel.MAP,REPAIR:axis_panel.PATCH,DIRECT:axis_panel.OWN,JOINT:axis_panel.PAIRED,NATURAL:axis_panel.PAIRED}
    require(footer["complete"] and head["arms"]==arms[head["format"]] and
            tuple(head["modes"])==(COMPARE if head["format"]==NATURAL else degree_check.MODES),"panel")
    require(footer["data"]=={c:d["dump_sha256"] for c,d in head["data"].items()} and
            all(head[k]==footer[k] for k in ("boot","binary")),"identity")
    for row,expected in zip(rows,packet(head),strict=True):
        c,arm,task=expected
        require(tuple(row[f] for f in ("case","layout","task"))==expected and
                row["k"]==head["cap"],"order")
        require(row["status"]==0 and not row["timeout"] and "error" not in row and row["rss"]>0,"process")
        if task=="build":
            if arm==head["arms"][0]:
                builds={}
                baseline={}
            builds[arm]=row
            axis_panel.verify_build(head,row,builds)
            build=row
            modes={}
            continue
        samples=modes[task]=row["events"]
        truth=head["data"][c]["answers"]
        require(len(truth) in (4,8) and [q["bits"] for q in truth]==list(range(4))*(len(truth)//4),"packet")
        if arm in ("auto","aligned","repaired"):
            baseline[task]=samples
        for i,(e,q,plan) in enumerate(zip(samples,truth,build["plans"],strict=True)):
            check(e,i,q,task,plan)
            if arm==position.DIRECT:
                occurrence.verify(e)
                if task!="natural":
                    occurrence.compare(e,baseline[task][i])
                else:
                    ref=baseline[task][i]
                    require(e["bytes"]<=ref["bytes"] and e["seeks"]==ref["seeks"],"physical traffic")
            if task=="natural":
                natural_check.compare(e,modes["infer"][i],plan["natural"])
            if arm in position.JOINT:
                occurrence.verify(e)
            if arm in ("strict","mapstrict","fixstrict","occurstrict","occurpriced"):
                require(e["bytes"]<=baseline[task][i]["bytes"],"matched transfer price")
                if arm=="occurpriced":
                    b=baseline[task][i]
                    require(e["bytes"]+64*e["seeks"]<=b["bytes"]+64*b["seeks"],"matched calls")
        if arm==position.DIRECT:
            baseline[task]=samples
        if task==head["modes"][-1]:
            require(row["image_sha256"]==build["image_sha256"],"mutated file")
            if head["format"]==NATURAL:
                for new,old in zip(modes["natural"],modes["rows"],strict=True):
                    require(new["bytes"]<=old["bytes"],"added file bytes")
            else:
                compare(modes)
        result=dict(case=c,layout=arm,k=row["k"],task=task,queries=len(samples),rss=row["rss"],
                    length=build["length"],ms=round(sum(e["ns"] for e in samples)/1e6,2))
        for key in ("bytes","seeks","leaves","axis_pages","axis_bytes","descriptor_rows","owner_rows",
                    "matrix_rows","separated","coalesced","decoded","local_read_bytes","buffered","sorted"):
            result[key]=sum(e[key] for e in samples)
        for key in ("peak_pairs","peak_slots","peak_queue_bytes","peak_heads","peak_axis_bytes","materialized"):
            result[key]=max(e[key] for e in samples)
        if head["format"]==NATURAL:
            for key in (*natural_check.FIELDS,"generated_slots","rank_reads"):
                result[key]=sum(e[key] for e in samples)
            for key in ("peak_run_bytes","peak_rank_bytes"):
                result[key]=max(e[key] for e in samples)
        yield result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger",type=Path)
    parser.add_argument("--replay",action="store_true")
    parser.add_argument("--input",type=Path)
    parser.add_argument("--binary",type=Path)
    parser.add_argument("--cases",nargs="+",choices=(*axis_panel.CASES,*PROBES,*position.SHAPED),default=list(PROBES[:3]))
    parser.add_argument("--cap",type=int,default=128)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--positions",action="store_true")
    mode.add_argument("--repaired",action="store_true")
    mode.add_argument("--occurrences",action="store_true")
    mode.add_argument("--joint",action="store_true")
    mode.add_argument("--natural",action="store_true")
    parser.add_argument("--deadline",type=int,default=120)
    parser.add_argument("--reserve-gib",type=int,default=15)
    args=parser.parse_args()
    if not args.replay:
        require(args.input and args.binary and args.cap>0 and
                len(args.cases)==len(set(args.cases)),"binary, input, positive cap, unique cases")
        require(not (args.positions or args.repaired or args.occurrences or args.joint or args.natural) or args.cap<=256,"position audit limit")
        measure(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
