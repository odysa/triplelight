"""Matched directory portfolios with independent reconstruction and visit ledgers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile

import axis_panel
import disk_panel as disk
import panel
from panel import require
import screen_check as screen

ROOT=Path(__file__).resolve().parent
VERSION="tl-directory-coverage-1"
PORTFOLIO=["plain",*screen.TAGS]
CONTROL=("diagonal","apart","cross","extreme")
FIELDS=("order","sample","kind","rows","hash")
SCAN=("order","rows","hash")


def fixture(path,case):
    """Miss inside both marginal supports, in a gap, or outside the local box."""
    limit=(1<<64)-1
    n=1<<15
    audit=[]
    with path.open("xb") as out:
        for i in range(n):
            if case=="diagonal":
                row=i,13,i
                other=i^128
            elif case=="apart":
                row=i,13,i*255
                other=i*255+100
            elif case=="cross":
                row=i,(i>>5)&7,(i&255)^((i&128)>>1)
                other=row[2]^128
            elif case=="extreme":
                row=(i*limit//(n-1)),limit,limit-i*limit//(n-1)
                other=row[2]^(1<<47)
            else:
                raise ValueError(case)
            out.write(struct.pack("<3Q",*row))
            if i in (0,n//3,2*n//3,n-1):
                audit.append([*row,other])
    return dict(pattern=case,rows=n,dump_sha256=disk.sha(path),oracle=True,samples=audit)


def packet(head):
    for case in head["data"]:
        yield case,"","truth",None
        for name in head["portfolio"]:
            yield case,name,"build",None
            for rank in range(6):
                for task in ("scan","scan_physical"):
                    yield case,name,task,rank
            for task in ("peek","peek_physical"):
                yield case,name,task,None


def measure(args):
    source=args.input.resolve(strict=True)
    exe=args.binary.resolve(strict=True)
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"disk reserve")

    def attempt(path,arm,parameter,*extra):
        guard()
        return panel.attempt(exe,path,arm,parameter,args.deadline,extra,guard)

    with args.ledger.open("x") as output,tempfile.TemporaryDirectory(dir=source,prefix="screen-") as tmp:
        def save(row):
            print(json.dumps(row,separators=(",",":")),file=output,flush=True)
        tmp=Path(tmp)
        guard()
        paths,meta=disk.inputs(argparse.Namespace(input=source,oracle_limit=1_000_000,
                                                  cases=[c for c in args.cases if c not in CONTROL]),tmp)
        for case in args.cases:
            if case in CONTROL:
                paths[case]=tmp/(case+".bin")
                meta[case]=fixture(paths[case],case)
            else:
                meta[case]["samples"]=axis_panel.trace(case,paths[case],meta[case]["rows"])
            require(meta[case]["oracle"] and meta[case]["rows"]>args.cap,"requires bounded tree")
        files=[*ROOT.rglob("*.rs"),*ROOT.glob("*.py"),
               *(ROOT.parent/(f+".rs") for f in ["contract","operations","permutations"])]
        k=args.cap
        head=dict(format=VERSION,portfolio=PORTFOLIO,prices=args.prices,binary=disk.sha(exe),
                  cap=k,data=meta,boot=panel.boot(),os=platform.system(),
                  kernel=platform.release(),machine=platform.machine(),
                  revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                  compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                  code={str(p.relative_to(ROOT.parent)):disk.sha(p) for p in sorted(files)},
                  deadline=args.deadline,reserve_gib=args.reserve_gib)
        save(head)
        image,spill,queries=(tmp/name for name in ("image","spill","queries"))
        spec="b"+"+".join(map(str,args.prices))+f"@occurrences{k}"
        for case,name,task,rank in packet(head):
            src=paths[case]
            n=meta[case]["rows"]
            samples=meta[case]["samples"]
            row=dict(case=case,arm=name,task=task,rank=rank)
            try:
                if task=="truth":
                    queries.write_bytes(b"".join(struct.pack("<4Q",*v) for v in samples))
                    row.update(attempt(src,"truth",n,queries))
                elif task=="build":
                    print(case,k,name,flush=True)
                    arg=spec if name=="plain" else name+"~"+spec
                    row.update(attempt(src,"stream",arg,spill,image))
                    require(row["status"]==0,"build failed")
                    row.update(image_sha256=disk.sha(image),length=image.stat().st_size,
                               scratch_length=spill.stat().st_size)
                    if name=="plain":
                        tree=screen.Tree(src,image,n,k,samples)
                        row["audit"]=tree.audit
                    expected,operation=tree.expected(name)
                    row["model_sha256"]=sha256(expected).hexdigest()
                    require(expected==image.read_bytes(),"different bytes in stored directory")
                    row["model"]=operation
                    row["visits"]=tree.estimates(name)
                    del expected
                elif task.startswith("scan"):
                    row.update(attempt(image,"disk"+task[4:],rank,str(k)))
                else:
                    row.update(attempt(image,task,k,queries))
                    row["image_sha256"]=disk.sha(image)
                    if task=="peek_physical":
                        image.unlink()
                        spill.unlink()
                        if name==PORTFOLIO[-1]:
                            del tree
                require(row["status"]==0 and not row["timeout"],"diagnostic failed")
            except Exception as error:
                row["error"]=str(error)
                save(row)
                raise
            save(row)
        save(dict(complete=True,boot=panel.boot(),binary=disk.sha(exe),
                  data={c:disk.sha(p) for c,p in paths.items()}))


def same(event,reference,fields):
    for key in fields:
        require(event[key]==reference[key],f"changed {key} {event[key]} vs {reference[key]}")


def verify_build(head,row,base):
    name=row["arm"]
    k=head["cap"]
    n=head["data"][row["case"]]["rows"]
    event,=row["events"]
    prefix=event["prefix_prices"]
    require((event["mode"],event["compression"],event["limit"],prefix)
            ==("occurrences","PrivateBoth",k,head["prices"]),"leaf configuration")
    require(event["rows"]==event["checked"]==n and event["input_bytes"]==24*n,"stream")
    require(event["scratch_bytes"]==row["scratch_length"]==event["replicas"]==0,"spill or replica")
    require(row["image_sha256"]==row["model_sha256"],"ledger reconstruction")
    require(row["length"]==event["image_bytes"]==event["window_bytes"]+event["directory_bytes"]
            ==event["framing"]+event["payload"]+event["navigation"],"byte ledger")
    require(event["windows"]==(n+k-1)//k and not event["screen_tests"],"full scan")
    if name=="plain":
        require(event["magic"]=="TLGRID01" and row["audit"]["rows"]==n and not row["model"],
                "plain layout")
        require(event["screen_records"]==event["screen_metadata"]==0,"plain mask counters")
        return
    require(event["magic"]=="TLMASK01" and event["screening"]==screen.NAMES[name],"directory policy")
    same(event,row["model"],row["model"])
    same(event,base["events"][0],("directory_bytes","windows","window_bytes","framing","payload",
                                  "navigation","parts","decoded","buffered","sorted"))
    require(event["screen_records"]==event["mask_records"] and
            event["screen_metadata"]==8*(event["mask_records"]+event["mask_spare"]),"coverage")
    require(event["read_bytes"]==base["events"][0]["read_bytes"]+event["screen_metadata"],
            "read charge for metadata")
    require(event["mask_projections"]>=0 and event["mask_heap"]>0,"placement counters")


def verify_scan(event,reference,build):
    same(event,reference,SCAN)
    same(event,build,("screen_records","screen_metadata","directory_bytes","window_bytes"))
    require(event["file_bytes"]==event["file_read_bytes"]==build["image_bytes"] and
            event["file_seeks"]==event["window_reads"]+event["directory_calls"] and
            event["window_reads"]==build["windows"] and not event["reopened"] and
            not event["screen_tests"],"complete ordered scan")


def report(row,expected,truth,base):
    out=dict(case=row["case"],arm=row["arm"],task=row["task"],requests=0,
             bytes=0,metadata=0,rejected=0,saved=0,seeks=0)
    for event,model,reference,plain in zip(row["events"],expected,truth,base,strict=True):
        same(event,reference,FIELDS)
        same(event,model,model)
        require(event["bytes"]==event["directory"]+event["images"],"request extents")
        require(all(event[k]<=plain[k] for k in ("directory","images","seeks","leaves")),
                "new physical visit")
        out["requests"]+=1
        out["bytes"]+=event["bytes"]
        out["metadata"]+=event["screen_metadata"]
        out["rejected"]+=event["screen_rejected"]
        out["saved"]+=int(event["bytes"]<plain["bytes"])
        out["seeks"]+=event["seeks"]
    return out


def replay(path):
    head,*rows,footer=axis_panel.records(path)
    require(head["format"]==VERSION and head["portfolio"]==PORTFOLIO and
            1<=head["cap"]<=256 and len(head["prices"])==4 and
            all(0<=n<65536 for n in head["prices"]),"registered schedule")
    require(footer["complete"] and head["data"] and
            footer["data"]=={c:d["dump_sha256"] for c,d in head["data"].items()} and
            all(footer[k]==head[k] for k in ("binary","boot")),"identity")
    for row,want in zip(rows,packet(head),strict=True):
        require(tuple(row[f] for f in ("case","arm","task","rank"))==want,"missing attempt")
        case,name,task,rank=want
        require(row["status"]==0 and not row["timeout"] and "error" not in row and row["rss"]>0,
                "failed process")
        if task=="truth":
            scans=[e for e in row["events"] if "kind" not in e]
            truth=[e for e in row["events"] if "kind" in e]
            samples=head["data"][case]["samples"]
            require(len(samples)==4 and [e["order"] for e in scans]==list(range(6)),"oracle")
            for event,(q,_,_) in zip(truth,screen.queries(samples),strict=True):
                require(tuple(event[f] for f in FIELDS[:3])==q,"changed request")
            plain={}
            costs={}
        elif task=="build":
            if name=="plain":
                base=row
            build=row
            verify_build(head,row,base)
            if name!="plain":
                costs[name]=row["events"][0]["mask_accepts"]
                if name=="best":
                    require(costs["best"]<=min(costs.values()) and costs["axes"]<=costs["one"],
                            "virtual objective increased")
        elif task.startswith("scan"):
            event,=row["events"]
            verify_scan(event,scans[rank],build["events"][0])
            if name=="plain":
                plain[task,rank]=event
            else:
                control=plain[task,rank]
                require(event["local_read_bytes"]==control["local_read_bytes"]+event["screen_metadata"],
                        "full scan metadata charge")
        else:
            require(row["image_sha256"]==build["image_sha256"],"changed image")
            if name=="plain":
                plain[task]=row["events"]
            yield report(row,build["visits"],truth,plain[task])


def main():
    flags=argparse.ArgumentParser(description=__doc__)
    flags.add_argument("ledger",type=Path)
    flags.add_argument("--binary",type=Path)
    flags.add_argument("--input",type=Path)
    flags.add_argument("--cap",type=int,default=256)
    flags.add_argument("--prices",nargs=4,type=int,default=[1]*4)
    flags.add_argument("--cases",nargs="+",default=list(CONTROL))
    flags.add_argument("--deadline",type=float,default=120.0)
    flags.add_argument("--reserve-gib",type=int,default=15)
    flags.add_argument("--replay",action="store_true")
    args=flags.parse_args()
    if not args.replay:
        require(args.input and args.binary and 0<args.cap<=256 and
                len(set(args.cases))==len(args.cases) and all(0<=n<65536 for n in args.prices),
                "expected binary, input and valid parameters")
        measure(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
