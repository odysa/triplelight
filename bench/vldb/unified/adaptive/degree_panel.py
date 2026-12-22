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
import histogram_check as histogram
import floor_check
import private_check
import route_check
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
RUNS=natural_check.RUNS
PROBES=("gap","diagonal","rectangle",*RUNS,*histogram.PROBES)

GROUPED="tl-degree-join-7"
ARCHIVES={"b":(private_check,"PrivateBoth",axis_panel.RUN_ARMS),
          "z":(floor_check,"MinBytes",axis_panel.FLOOR_ARMS)}
PREVIOUS={VERSION:list(LAYOUTS),POSITION:axis_panel.MAP,REPAIR:axis_panel.PATCH,
          DIRECT:axis_panel.OWN,JOINT:axis_panel.PAIRED,NATURAL:axis_panel.PAIRED}


def choices(args):
    if args.aggregate:
        _,name,arms=ARCHIVES[args.aggregate]
        return dict(format=GROUPED,arms=arms,modes=histogram.MODES,compression=name,
                    pricing=args.prices,aggregate=args.aggregate)
    version=next((v for v,yes in ((NATURAL,args.natural),(JOINT,args.joint),
                                 (DIRECT,args.occurrences),(REPAIR,args.repaired),
                                 (POSITION,args.positions)) if yes),VERSION)
    return dict(format=version,arms=PREVIOUS[version],
                modes=COMPARE if args.natural else degree_check.MODES)


def controls(header):
    version=header["format"]
    if version==GROUPED:
        _,name,arms=ARCHIVES[header["aggregate"]]
        valid=header["compression"]==name and len(header["pricing"])==4
        require(valid and all(0<=x<65536 for x in header["pricing"]),"archive pricing")
        modes=histogram.MODES
    else:
        arms=PREVIOUS[version]
        modes=COMPARE if version==NATURAL else degree_check.MODES
    require(header["arms"]==arms and tuple(header["modes"])==modes,"panel")


def fixture(path,kind):
    with path.open("xb") as out:
        if kind in RUNS:
            natural_check.write_runs(out,kind)
        elif kind in histogram.PROBES:
            histogram.write(out,kind)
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
        head=dict(**choices(args),binary=disk.sha(exe),cap=k,data=meta,
                  boot=panel.boot(),os=platform.system(),kernel=platform.release(),machine=platform.machine(),
                  revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                  compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                  code={str(p.relative_to(ROOT.parent)):disk.sha(p) for p in sorted(files)},
                  deadline=args.deadline,reserve_gib=args.reserve_gib)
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
                    policy=""
                    if args.aggregate and arm!="repaired":
                        policy=args.aggregate+"+".join(map(str,args.prices))+"@"
                    row.update(attempt(raw,"stream",f"{policy}{arm}{k}",spill,image))
                    require(row["status"]==0,"build failed")
                    _,limit=axis_panel.context(arm)
                    row.update(image_sha256=disk.sha(image),length=image.stat().st_size,
                               scratch_length=spill.stat().st_size)
                    if not limit:
                        row["baseline"]=page_check.validate(raw,image,n,k,mode="auto")
                    forecast=histogram.bill if args.aggregate else args.natural
                    tree=degree_check.Tree(histogram.profile if args.aggregate else None)
                    if arm in position.ALL:
                        if arm==position.DIRECT:
                            reference=[]
                        paired=((args.joint or args.natural or args.aggregate=="z") and
                                (arm==position.DIRECT or arm in position.JOINT))
                        options={}
                        if args.aggregate and arm!="repaired":
                            module,name,_=ARCHIVES[args.aggregate]
                            walk=module.Forecast([],args.prices,name)
                            options=dict(arrange=walk.arrange,selector=walk.selector)
                        row["audit"],_,row["positions"]=position.audit(
                            raw,image,n,k,arm,[],tree.observe,reference if paired else None,
                            capture=tree.capture if forecast else None,**options)
                    else:
                        row["audit"],_=axis_check.audit(image,n,k,limit,[],arm in axis_panel.FEES,
                                                        axis_panel.FEES.get(arm),tree.observe)
                    row["plans"]=list(tree.forecast(truth,k,forecast))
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
    for field,expected in plan["by_mode"]["infer" if mode in histogram.PLANS else mode].items():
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
    head,*rows,footer=axis_panel.records(path)
    controls(head)
    grouped=head["format"]==GROUPED
    require(footer["complete"],"incomplete capture")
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
                if task not in histogram.PLANS and not grouped:
                    occurrence.compare(e,baseline[task][i])
                else:
                    ref=baseline[task][i]
                    require(e["bytes"]<=ref["bytes"] and e["seeks"]==ref["seeks"],"physical traffic")
            if grouped and task in histogram.PLANS:
                histogram.compare(task,e,plan["natural"][task],modes,i)
            elif task=="natural":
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
            if head["format"] in (NATURAL,GROUPED):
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
        if head["format"] in (NATURAL,GROUPED):
            fields=(*natural_check.FIELDS,"generated_slots","rank_reads")
            if grouped:
                fields=(*histogram.FIELDS,*private_check.LOCAL,"generated_slots","generated_literals",
                        "rank_reads","expanded_slots","representatives","reorder_slots","reads")
            for key in fields:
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
    parser.add_argument("--cases",nargs="+",choices=(
        *axis_panel.CASES,*PROBES,*position.SHAPED,*route_check.PATTERNS,*private_check.PATTERNS),
        default=list(PROBES[:3]))
    parser.add_argument("--cap",type=int,default=128)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--positions",action="store_true")
    mode.add_argument("--repaired",action="store_true")
    mode.add_argument("--occurrences",action="store_true")
    mode.add_argument("--joint",action="store_true")
    mode.add_argument("--natural",action="store_true")
    mode.add_argument("--aggregate",choices=tuple(ARCHIVES),help="b private or z projected")
    parser.add_argument("--prices",nargs=4,type=int)
    parser.add_argument("--deadline",type=int,default=120)
    parser.add_argument("--reserve-gib",type=int,default=15)
    args=parser.parse_args()
    if not args.replay:
        require(args.input and args.binary and args.cap>0 and
                len(args.cases)==len(set(args.cases)),"binary, input, positive cap, unique cases")
        require(not (args.positions or args.repaired or args.occurrences or args.joint or args.natural or args.aggregate) or args.cap<=256,"position audit limit")
        if args.aggregate:
            args.prices=args.prices or [1,1,1,1]
            require(all(0<=x<65536 for x in args.prices),"price outside u16")
        else:
            require(not args.prices,"prices require --aggregate")
        measure(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
