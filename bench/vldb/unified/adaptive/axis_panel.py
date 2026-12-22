"""Paired primary and one-owner controls with physical reconstruction."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile

import axis_check
import ordered_check
import route_check
import turn_check
import prefix_check
import coalesced_check
import floor_check
import private_check
import natural_check
import disk_panel as disk
import page_check
import panel
import position_check as position
import occurrence_check as occurrence
from panel import require
import scale_panel
import seeded

ROOT=Path(__file__).resolve().parent
VERSION="tl-axis-placement-1"
LAYOUTS={"auto":("auto",0),"solo":("auto",1),"pooled":("auto",64),
         "online":("online",0),"streamed":("online",64)}
DELAY="tl-axis-placement-2"
POSITION="tl-axis-placement-3"
MAP=["auto",*position.ARMS]
REPAIR="tl-axis-placement-4"
PATCH=["auto",*position.LOCAL,*position.REPAIR]
DIRECT="tl-axis-placement-5"
OWN=["repaired","fixstrict",position.DIRECT]
JOINT="tl-axis-placement-6"
ORDERED="tl-axis-placement-7"
ROUTES="tl-axis-placement-8"
FORWARD="tl-axis-placement-9"
TURN="tl-axis-placement-10"
PREFIX="tl-axis-placement-11"
RUNS="tl-axis-placement-12"
FLOOR="tl-axis-placement-13"
PRIVATE="tl-axis-placement-14"
RUN_ARMS=["repaired",position.DIRECT]
TURN_ARMS=["repaired",position.DIRECT,"occurlate","occurstrict"]
FLOOR_ARMS=[*TURN_ARMS,"occurpriced"]
READERS={ORDERED:("direct",),ROUTES:("direct",*route_check.MODES),FORWARD:("direct",*route_check.MODES,"forward"),TURN:("physical",),PREFIX:("physical",),RUNS:("physical",),FLOOR:("physical",),PRIVATE:("physical",)}
PAIRED=[*OWN,*position.JOINT]
FEES={"late":None,"strict":0,"priced":64}
LATE=[*list(LAYOUTS)[:3],*FEES]
CASES=("ontology","citations","skew","cube","braid","wide","thin")


def context(layout):
    if layout in position.JOINT:
        return position.DIRECT,64
    if layout in position.ALL:
        local="repaired" if layout in position.REPAIR else "aligned"
        return (local,64) if layout in position.FEES else (layout,0)
    return ("auto",64) if layout in FEES else LAYOUTS[layout]


def covered(arm,trial,base,physical=""):
    fees=position.FEES if arm in position.FEES else FEES
    if arm in position.ALL or arm in fees:
        require(trial["peak_pending_rows"]==base["peak_pending_rows"],"uncoupled queue")
    if arm==position.DIRECT or arm in position.JOINT:
        occurrence.verify(trial)
        if arm==position.DIRECT:
            occurrence.compare(trial,base,physical)
    if arm not in fees:
        return
    if fees[arm] is not None:
        for price in (0,fees[arm]):
            def charge(e):
                return e[physical+"bytes"]+price*e[physical+"seeks"]
            require(charge(trial)<=charge(base),"per-request cost")


def trace(name,source,n):
    if name=="skew":
        return list(scale_panel.samples(source,n,seeded.SEED))
    chosen=[]
    with source.open("rb") as file:
        for rank in [n//10,n//3,2*n//3,9*n//10]:
            file.seek(24*rank)
            chosen.append(page_check.TRIPLE.unpack(file.read(24)))
        seen={(s,p):set() for s,p,_ in chosen}
        file.seek(0)
        while data:=file.read(24*4096):
            for s,p,o in page_check.TRIPLE.iter_unpack(data):
                if (s,p) in seen:
                    seen[s,p].add(o)
    out=[]
    for s,p,o in chosen:
        absent=o
        while absent in seen[s,p]:
            absent=(absent+1)%(1<<64)
        out.append([s,p,o,absent])
    return out


def packet(head):
    for case in head["data"]:
        yield case,"",0,"truth",None
        for k in head["caps"]:
            for arm in head["arms"]:
                yield case,arm,k,"build",None
                for i in range(6):
                    yield case,arm,k,"scan",i
                    for reader in READERS.get(head["format"],()):
                        yield case,arm,k,"scan_"+reader,i
                yield case,arm,k,"peek",None
                for reader in READERS.get(head["format"],()):
                    yield case,arm,k,"peek_"+reader,None


def measure(args):
    source=args.input.resolve(strict=True)
    exe=args.binary.resolve(strict=True)
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"disk reserve")

    def attempt(path,arm,parameter,*extra):
        guard()
        return panel.attempt(exe,path,arm,parameter,args.deadline,extra,guard)

    with args.ledger.open("x") as output,tempfile.TemporaryDirectory(dir=source,prefix="axis-") as temp:
        def save(obj):
            print(json.dumps(obj,separators=(",",":")),file=output,flush=True)
        temp=Path(temp)
        args.oracle_limit=1_000_000
        guard()
        paths,meta=disk.inputs(args,temp)
        require(all(x["oracle"] for x in meta.values()),"bounded truth process only")
        for case,d in meta.items():
            d["samples"]=trace(case,paths[case],d["rows"])
        files=[*ROOT.rglob("*.rs"),*ROOT.glob("*.py"),
               *(ROOT.parent/(f+".rs") for f in ["contract","operations","permutations"])]
        prefixing=args.prefix_prices is not None
        runs=args.run_fee is not None
        compact=args.compression is not None
        inline=args.private is not None
        held=args.compression=="y" or inline
        turning=args.turn_price is not None or prefixing
        ordered=args.ordered or args.routes or args.forward or turning
        head=dict(format=PRIVATE if inline else FLOOR if compact else RUNS if runs else PREFIX if prefixing else TURN if turning else FORWARD if args.forward else ROUTES if args.routes else ORDERED if args.ordered else JOINT if args.joint else DIRECT if args.occurrences else REPAIR if args.repaired else POSITION if args.positions else DELAY if args.deferred else VERSION,binary=disk.sha(exe),caps=args.caps,data=meta,
                  boot=panel.boot(),os=platform.system(),kernel=platform.release(),machine=platform.machine(),
                  revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                  compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                  code={str(p.relative_to(ROOT.parent)):disk.sha(p) for p in sorted(files)},
                  arms=RUN_ARMS if runs or held else FLOOR_ARMS if compact else TURN_ARMS if turning else PAIRED if args.joint or ordered else OWN if args.occurrences else PATCH if args.repaired else MAP if args.positions else LATE if args.deferred else list(LAYOUTS) if args.online else list(LAYOUTS)[:3],
                  deadline=args.deadline,reserve_gib=args.reserve_gib)
        if prefixing:
            head["prefix_prices"]=args.prefix_prices
            if inline:
                head["compression"]=private_check.MODES[args.private]
            if compact:
                head["compression"]=floor_check.MODES[args.compression]
            if runs:
                head["run_mode"]=coalesced_check.MODES[args.run_mode or "r"]
                head["run_fee"]=args.run_fee
            head["cyclic_only"]=args.cyclic_only
        elif turning:
            head["turn_price"]=args.turn_price
        save(head)
        image,spill,queries=(temp/name for name in ("image","spill","queries"))
        for case,arm,k,task,rank in packet(head):
            url=paths[case]
            samples=meta[case]["samples"]
            n=meta[case]["rows"]
            row=dict(case=case,layout=arm,k=k,task=task,order=rank)
            try:
                if task=="truth":
                    queries.write_bytes(b"".join(struct.pack("<4Q",*v) for v in samples))
                    row.update(attempt(url,"truth",n,queries))
                elif task=="build":
                    print(case,k,arm,flush=True)
                    price=""
                    if turning and arm!="repaired":
                        if prefixing:
                            price=("c" if args.cyclic_only else "")+"+".join(map(str,args.prefix_prices))+"@"
                            if inline:
                                price=args.private+price
                            if compact and args.compression!="o":
                                price=args.compression+price
                            if runs:
                                price=(args.run_mode or "r")+price[:-1]+f"+{args.run_fee}@"
                        else:
                            price=f"{args.turn_price}@"
                    row.update(attempt(url,"stream",f"{price}{arm}{k}",spill,image))
                    require(row["status"]==0,"build failed")
                    parent,limit=context(arm)
                    row.update(image_sha256=disk.sha(image),length=image.stat().st_size,
                               scratch_length=spill.stat().st_size)
                    if not limit:
                        row["baseline"]=page_check.validate(url,image,n,k,mode="auto" if arm in position.ALL else parent)
                    if args.deferred:
                        row["body_sha256"]=hashlib.sha256(image.read_bytes()[:-28]).hexdigest()
                    if arm in position.ALL:
                        if arm==position.DIRECT:
                            reference=[]
                        paired=not (runs or held) and (args.joint or ordered) and (arm==position.DIRECT or arm in position.JOINT)
                        walk=None
                        selector=None
                        if compact or inline:
                            checks=private_check if inline else floor_check
                            walk=checks.Forecast(samples,args.prefix_prices,head["compression"])
                            selector=walk.selector
                        elif runs:
                            walk=coalesced_check.Forecast(samples,(args.prefix_prices,args.run_fee,head["run_mode"]))
                        elif prefixing:
                            walk=prefix_check.Forecast(samples,(args.prefix_prices,args.cyclic_only))
                        elif turning:
                            walk=turn_check.Forecast(samples,args.turn_price)
                        elif args.routes or args.forward:
                            walk=ordered_check.Family(samples,READERS[head["format"]][1:])
                        elif args.ordered:
                            walk=ordered_check.Forecast(samples)
                        row["audit"],row["plans"],row["positions"]=position.audit(
                            url,image,n,k,arm,samples,reference=reference if paired else None,walk=walk,
                            arrange=walk.arrange if turning else None,selector=selector)
                        if walk:
                            row["walk"]=walk.payload()
                    else:
                        row["audit"],row["plans"]=axis_check.audit(image,n,k,limit,samples,
                                                                    arm in FEES,FEES.get(arm))
                elif task.startswith("scan"):
                    row.update(attempt(image,"disk"+task[4:],rank,str(k)))
                else:
                    row.update(attempt(image,task,k,queries))
                    row["image_sha256"]=disk.sha(image)
                    if not ordered or task=="peek_"+READERS[head["format"]][-1]:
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


def verify_build(header,row,builds):
    e,=row["events"]
    n=header["data"][row["case"]]["rows"]
    k=row["k"]
    info=row["audit"]
    parent,h=context(row["layout"])
    mapped=row["layout"] in position.ALL
    lazy=row["layout"] in FEES or row["layout"] in position.FEES
    base=builds[parent]
    require(n==e["rows"]==e["checked"] and n*24==e["input_bytes"],"SPO rows")
    require(e["mode"]==row["layout"] and e["limit"]==k and e["windows"]==(n+k-1)//k,"plan")
    require(e["magic"]==("TLAXIS02" if lazy else "TLAXIS01" if h else "TLGRID01"),"format")
    require(row["length"]==e["image_bytes"]==e["directory_bytes"]+e["window_bytes"]==
            sum(e[k] for k in ("navigation","framing","replicas","payload")),"image accounting")
    require(e["replicas"]==row["scratch_length"]==e["scratch_bytes"]==0,"extra state")
    require(info["restored"]==base["length"] and info["restored_sha256"]==base["image_sha256"],
            "restored archive differs")
    require(info["saved"]==info["removed"]-info["axis_bytes"]==base["length"]-row["length"]>=0,
            "byte optimum")
    require(info["single_saving"]==base["audit"]["single_saving"],"control changed")
    if h==1:
        require(info["pooled"]==0 and info["single_saving"]==info["saved"],"single control")
    if h:
        if row["layout"] not in ("priced","occurpriced"):
            require(info["saved"]>=info["single_saving"],"feasible control")
        if row["layout"]=="late":
            require(row["body_sha256"]==builds["pooled"]["body_sha256"],"changed eager body")
        if row["layout"] in ("strict","priced"):
            lower=("late" if "late" in builds else "pooled") if row["layout"]=="strict" else "strict"
            require(builds[lower]["length"]<=row["length"]<=base["length"],"nested policies")
        if row["layout"] in position.JOINT:
            lower={"occurstrict":"occurlate","occurpriced":"occurstrict"}.get(row["layout"])
            if lower:
                require(builds[lower]["length"]<=row["length"]<=base["length"],"joint fee nesting")
    else:
        require(row["baseline"]["nodes"]==info["directories"] and info["groups"]==0,"old tree")
    require(info["groups"]==e["axis_pages"] and info["axis_ids"]==e["axis_ids"] and
            info["axis_bytes"]==e["axis_bytes"] and e["axis_rejected"]==0,"axis totals")
    if mapped:
        counts=row["positions"]
        require(counts["parts"]==e["parts"] and
                counts["rows"]==n==sum(counts.get(k,0) for k in position.SHAPES),"position coverage")
        require(e["navigation"]==56*(e["windows"]+info["directories"]-1)+
                info["axis_bytes"]-12*info["groups"]+counts.get("link_bytes",0),"position navigation")
        removed=0 if row["layout"] in position.JOINT else info["removed"]
        require(e["payload"]==24*e["parts"]+counts["body"]+counts["gaps"]-removed,
                "matrix accounting")
        control=builds[header["arms"][0]]["events"][0]
        require((e["parts"],e["windows"])==(control["parts"],control["windows"]),"new tile plan")
        if row["layout"]==position.DIRECT or row["layout"] in position.JOINT:
            occurrence.verify(e,counts)
            require(row["length"]<=builds["repaired"]["length"],"larger occurrence file")
        prev={"products":"positions","aligned":"products","mapstrict":"aligned",
              "repaired":"aligned","fixstrict":"repaired"}.get(row["layout"])
        if prev and row["layout"]!=header["arms"][0]:
            require(row["length"]<=builds[prev]["length"],"larger body")
        if row["layout"] in position.REPAIR or row["layout"]==position.DIRECT or row["layout"] in position.JOINT:
            require(sum(int(k)*v for k,v in counts["support"].items())==counts.get("moved",0)
                    <=counts["patched"],"moved occurrence charge")
        if row["layout"] in position.JOINT:
            prior=base["positions"]
            require(all(counts.get(f,0)==prior.get(f,0) for f in ("offered","overpriced","underpriced")),
                    "changed opportunity set")
            require(counts.get("generated_slots",0)==prior.get("generated_slots",0)+
                    counts.get("activated",0)-counts.get("retired",0),"net carrier change")
            require(counts.get("reassigned_rows",0)==
                    sum(counts.get(f,0) for f in ("activated","retired","rotated")),
                    "reassignment charge")
        elif h:
            require(counts==base["positions"],"changed position assignment")
    expected=(15 if mapped else 52)*e["parts"]+28*e["windows"]+8*info["directories"]+28+12*info["groups"]
    require(expected==e["framing"],"framing")
    old=base["events"][0]
    masks=e.get("link_bytes",0)-old.get("link_bytes",0)
    require(e["parts"]==old["parts"] and e["payload"]==old["payload"]-info["removed"]-masks and
            e["navigation"]==old["navigation"]+info["axis_bytes"]-12*info["groups"]+masks,"owner transfers")


def records(path):
    path=Path(path)
    source=gzip.open if path.suffix==".gz" else open
    with source(path,"rt",encoding="utf-8") as lines:
        yield from map(json.loads,lines)


def replay(path):
    head,*rows,footer=records(path)
    arms={VERSION:[list(LAYOUTS),list(LAYOUTS)[:3]],DELAY:[LATE],POSITION:[MAP],REPAIR:[PATCH],DIRECT:[OWN],JOINT:[PAIRED],ORDERED:[PAIRED],ROUTES:[PAIRED],FORWARD:[PAIRED],TURN:[TURN_ARMS],PREFIX:[TURN_ARMS],RUNS:[RUN_ARMS],FLOOR:[RUN_ARMS,FLOOR_ARMS],PRIVATE:[RUN_ARMS]}
    require(footer["complete"] and head["arms"] in arms[head["format"]],"panel")
    if head["format"]==PRIVATE:
        require(head["compression"] in private_check.MODES.values(),"unknown inline policy")
    if head["format"]==FLOOR:
        require(head["compression"] in floor_check.MODES.values() and
                head["arms"]==(RUN_ARMS if head["compression"]=="KeepOwner" else FLOOR_ARMS),
                "incomplete compression portfolio")
    require(footer["data"]=={c:d["dump_sha256"] for c,d in head["data"].items()} and
            all(head[k]==footer[k] for k in ("boot","binary")),"identity")
    pending_scan = pending_peek = None
    for row,expected in zip(rows,packet(head),strict=True):
        c,arm,k,task,rank=expected
        require(tuple(row[f] for f in ("case","layout","k","task","order"))==expected,"order")
        require(row["status"]==0 and not row["timeout"] and "error" not in row and row["rss"]>0,"process")
        n=head["data"][c]["rows"]
        if task=="truth":
            oracle=[e for e in row["events"] if "kind" in e]
            scans=[e for e in row["events"] if "kind" not in e]
            require(len(oracle)==30*len(head["data"][c]["samples"]) and len(scans)==6,"oracle")
            continue
        if task=="build":
            if arm==head["arms"][0]:
                builds={}
            if arm==head["arms"][0]:
                full=[]
            builds[arm]=row
            verify_build(head,row,builds)
            build=row
            event,=build["events"]
            peak=peak_axis=queued=scan_ns=0
            if head["format"] in READERS:
                physical=head["format"] in (TURN,PREFIX,RUNS,FLOOR,PRIVATE)
                key="physical" if physical else "direct"
                plans=build["walk"] if head["format"] in (ROUTES,FORWARD) else {key:build["walk"]}
                pair={name:ordered_check.Pair(plans[name],name!=key,physical) for name in READERS[head["format"]]}
        if task.startswith("scan_"):
            direct,=row["events"]
            require(pending_scan is not None and pending_scan["order"]==rank,"missing paired scan")
            key=task[5:]
            pair[key].scan(rank,direct,pending_scan)
            if key==READERS[head["format"]][-1]:
                pending_scan=None
            continue
        if task.startswith("peek_"):
            require(row["image_sha256"]==build["image_sha256"],"changed direct archive")
            key=task[5:]
            require(pending_peek is not None,"missing paired prefix")
            rec,prefix=pending_peek
            values=pair[key].finish(row["events"],prefix)
            if key in ("direct","physical"):
                rec.update(values)
            else:
                rec[key]=values
            if key==READERS[head["format"]][-1]:
                if head["format"] in (ROUTES,FORWARD):
                    route_check.reconcile(rec)
                if head["format"]==TURN:
                    turn_check.report(rec,head,build)
                elif head["format"]==PREFIX:
                    prefix_check.report(rec,head,build)
                elif head["format"]==RUNS:
                    coalesced_check.report(rec,head,build)
                elif head["format"]==FLOOR:
                    floor_check.report(rec,head,build)
                elif head["format"]==PRIVATE:
                    private_check.report(rec,head,build)
                pending_peek=None
                yield rec
            continue
        if task=="scan":
            e,=row["events"]
            require(all(e[key]==scans[rank][key] for key in ("order","hash","rows")) and
                    e["order"]==rank and e["rows"]==n and e["batch"]==k,"scan order")
            require(e["file_bytes"]==e["file_read_bytes"]==e["upper_bytes"]==build["length"] and
                    e["reopened"]==e["axis_rejected"]==0,"one scan")
            require(e["window_reads"]==event["windows"] and
                    e["file_seeks"]==event["windows"]+build["audit"]["directories"]+1+event["axis_pages"],
                    "seeks")
            require(all(e[x]==event[x] for x in ("axis_pages","axis_bytes","axis_ids",
                                                 "window_bytes","directory_bytes")),"coverage")
            if arm==head["arms"][0]:
                full.append(e)
            covered(arm,e,full[rank],"file_")
            if arm==position.DIRECT or arm in position.JOINT:
                occurrence.verify(e,build["positions"])
            if arm in ("aligned","repaired",position.DIRECT):
                full[rank]=e
            peak=max(peak,e["peak_queue_bytes"])
            peak_axis=max(peak_axis,e["peak_axis_bytes"])
            queued=max(queued,e["peak_pending_rows"])
            scan_ns+=e["ns"]
            if head["format"] in READERS:
                require(pending_scan is None,"unconsumed paired scan")
                pending_scan=e
        if task!="peek":
            continue
        require(row["image_sha256"]==build["image_sha256"],"file changed")
        if arm==head["arms"][0]:
            baseline=row["events"]
        for answer,old,expected,plan in zip(row["events"],baseline,oracle,build["plans"],strict=True):
            covered(arm,answer,old)
            require(scale_panel.identity(answer)==scale_panel.identity(expected),"prefix mismatch")
            for field,bound in plan.items():
                require((answer[field]<=bound if answer["kind"]=="seek" else answer[field]==bound),
                        f"{field} actual {answer[field]} expected {bound} {c}/{arm}/{answer['kind']}")
            require(answer["bytes"]==answer["images"]+answer["directory"] and
                    answer["reads"]>=answer["seeks"],"physical counters")
        if arm in ("aligned","repaired",position.DIRECT):
            baseline=row["events"]
        rec=dict(case=c,layout=arm,k=k,bytes=build["length"],rss=build["rss"],
                 build_ms=round(event["build_write_ns"]/1e6,2),scans_ms=round(scan_ns/1e6,2),
                 queued=queued,peak=peak,peak_axis=peak_axis,groups=event["axis_pages"],
                 shared=build["audit"]["pooled"],axis_bytes=event["axis_bytes"])
        for name,order,kind in [("sp",0,"pair"),("so",1,"pair"),("po",3,"pair"),("hit",0,"hit")]:
            batch=[r for r in row["events"] if r["kind"]==kind and r["order"]==order]
            for f in ("bytes","leaves","seeks","axis_rejected"):
                rec[name+"_"+f]=sum(r[f] for r in batch)
        if arm in position.ALL:
            rec.update(body=build["positions"]["body"],**{f:build["positions"].get(f,0)
                       for f in (*position.SHAPES[:-1],"shifted","reflected")})
            if arm==position.DIRECT or arm in position.JOINT:
                name=build["positions"]
                rec.update({f:name.get(f,0) for f in ("generated_parts","generated_slots",
                          "carrier_s","carrier_o","representatives","rank_planes","peak_rank_bytes","event_bytes")})
                rec["rank_reads"]=event["rank_reads"]
                if head["format"] in (JOINT,ORDERED,ROUTES,FORWARD,TURN,PREFIX):
                    rec.update({f:name.get(f,0) for f in ("offered","overpriced","underpriced",
                               "reassigned","reassigned_rows","activated","retired","rotated","naive_removed")})
                    rec["net_removed"]=build["audit"]["removed"]
            if arm in position.REPAIR:
                rec.update(patched=build["positions"]["patched"],moved=build["positions"].get("moved",0),
                           support=build["positions"]["support"])
        if head["format"] in READERS:
            require(pending_peek is None,"unconsumed paired prefix")
            pending_peek=rec,row["events"]
        else:
            yield rec
    require(pending_scan is None and pending_peek is None,"incomplete pair")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("ledger",type=Path)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--against",type=Path,help="paired zero-price or cyclic-control ledger for --replay")
    p.add_argument("--input",type=Path)
    p.add_argument("--binary",type=Path)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--online",action="store_true")
    mode.add_argument("--deferred",action="store_true")
    mode.add_argument("--positions",action="store_true")
    mode.add_argument("--repaired",action="store_true")
    mode.add_argument("--occurrences",action="store_true")
    mode.add_argument("--joint",action="store_true")
    mode.add_argument("--ordered",action="store_true")
    mode.add_argument("--routes",action="store_true")
    mode.add_argument("--forward",action="store_true")
    mode.add_argument("--turn-price",type=int,choices=(0,4,6,8,256))
    mode.add_argument("--prefix-prices",nargs=4,type=int,metavar=("S","O","BY_S","BY_O"))
    p.add_argument("--cyclic-only",action="store_true")
    p.add_argument("--compression",choices=tuple(floor_check.MODES),help="o literal, y keep owner, x max repeats, z minimum bytes")
    p.add_argument("--private",choices=tuple(private_check.MODES),help="l sorted labels, e rank events, b both")
    p.add_argument("--run-fee",type=int,help="price each actual displacement byte, local arms only")
    p.add_argument("--run-mode",choices=tuple(coalesced_check.MODES),help="r joint, p after placement, u unpacked control")
    p.add_argument("--cases",nargs="+",choices=(*CASES,*position.SHAPED,*natural_check.RUNS,*route_check.PATTERNS,*private_check.PATTERNS),default=list(CASES))
    p.add_argument("--caps",type=int,nargs="+",default=[128])
    p.add_argument("--deadline",type=int,default=120)
    p.add_argument("--reserve-gib",type=int,default=15)
    args=p.parse_args()
    if args.prefix_prices is not None:
        require(all(0<=p<65536 for p in args.prefix_prices),"price outside u16")
    require(not args.cyclic_only or args.prefix_prices is not None,"cyclic constraint requires prefix prices")
    if args.run_fee is not None:
        require(args.prefix_prices is not None and not args.cyclic_only and
                0<=args.run_fee<65536,"invalid run fee or candidate set")
    require(args.run_mode is None or args.run_fee is not None,"missing run fee")
    require(not (args.compression and args.private),"choose one family")
    if args.compression or args.private:
        require(args.prefix_prices is not None and not args.cyclic_only and args.run_fee is None,
                "compression requires four prices only")
    if args.against:
        require(args.replay,"paired comparison runs on completed ledgers only")
        for path in (args.against,args.ledger):
            for _ in replay(path):
                pass
        verifier={RUNS:coalesced_check,FLOOR:floor_check,PRIVATE:private_check}.get(next(records(args.ledger))["format"],turn_check)
        summary=verifier.compare(records(args.against),records(args.ledger))
        if next(records(args.ledger))["format"]==PREFIX:
            summary["workload"]=prefix_check.compare(records(args.against),records(args.ledger))
        print(json.dumps(summary,indent=2))
        return
    if not args.replay:
        require(args.input and args.binary and min(args.caps)>0,"binary, input and caps required")
        require(not (args.positions or args.repaired or args.occurrences or args.joint or args.ordered or args.routes or args.forward or args.turn_price is not None or args.prefix_prices is not None) or max(args.caps)<=256,"position audit limit")
        measure(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
