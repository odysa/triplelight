"""Measure paired endpoint scans on one immutable image and a mirrored packet."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
import random
import shutil
import struct
import subprocess
import tempfile
from types import SimpleNamespace

import axis_panel
import disk_panel
import panel
from panel import require
import seeded
import sweep_check as model

VERSION="tl-anchor-sweep-1"
CASES=("ontology","citations","mixture","dense","disjoint","shared","ragged","overflow","extreme")
LAYOUTS=("anchors","bands","wide","one")
BYTES=16<<20
SAMPLE=17
SEED=0x5501
TRIPLE=struct.Struct("<3Q")


def generated(name):
    if name=="dense":
        for x in range(256):
            for y in range(512):
                yield x,7,y
    elif name=="disjoint":
        for i in range(65536):
            yield i*71,i%67,(i*40503)%65536
    elif name=="shared":
        for x in range(1024):
            for p in range(64):
                for y in range(3):
                    yield x,p,3*((x+11*p)%257)+y
    elif name=="ragged":
        for x in range(2049):
            for p in range(3):
                for y in range(1+(x*61+37*p)%37):
                    yield x,p,256*((x+7*p)%31)+5*y
    elif name=="overflow":
        for y in range(65536):
            yield y//32768,0,y
    elif name=="extreme":
        ids=(0,1,2,7,1<<32,(1<<63)+257,(1<<64)-1)
        for x in ids:
            for p in ids:
                for y in ids:
                    if (x+p+2*y)%5:
                        yield x,p,y
    else:
        raise ValueError("unknown synthetic case")


def fixture(name,source,folder,guard):
    if name in ("ontology","citations"):
        path,meta=panel.training(source/("l4-pilot-"+name))
        return path,dict(rows=meta["rows"],dump_sha256=meta["dump_sha256"])
    path=folder/"rows.bin"
    with path.open("xb",buffering=1<<20) as output:
        if name=="mixture":
            return path,seeded.generate(output,1_000_000,guard=guard)
        prior=None
        for row in generated(name):
            require(prior is None or prior<row,"non-strict source")
            prior=row
            output.write(TRIPLE.pack(*row))
    return path,dict(rows=path.stat().st_size//24,dump_sha256=disk_panel.sha(path))


def packet(source,n):
    """The three one-field patterns, all six unbound orders and unbound OPS again."""
    rng=random.Random(SEED)
    anchors=[]
    with source.open("rb") as file:
        for i in rng.choices(range(n),k=SAMPLE):
            file.seek(i*24)
            anchors.append(TRIPLE.unpack(file.read(24)))
    return ([[order,1,r[side]] for side,order in enumerate((1,3,5)) for r in anchors]
            +[[i,0,0] for i in (*range(6),5)])


def encode(queries):
    return b"".join(TRIPLE.pack(*r) for r in queries)


STANDARD=SimpleNamespace(VERSION=VERSION,CASES=CASES,BUDGETS=(0,BYTES),PROOF="proof",
                         PLANS=model.PLANS,fixture=fixture,forecast=model.forecast,
                         verify=model.verify,paired=model.paired)


def schedule(protocol=STANDARD):
    yield protocol.PROOF,None
    for direction,order in (("forward",protocol.PLANS),("reverse",protocol.PLANS[::-1])):
        for reader in order:
            yield reader,direction


def capture(args,protocol=STANDARD):
    exe=args.binary.resolve(strict=True)
    source=args.input.resolve(strict=True)
    root=Path(__file__).resolve().parent
    files=[*root.rglob("*.rs"),*root.glob("*.py"),
           *(root.parent/(s+".rs") for s in ("contract","operations","permutations"))]
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"reserved space")
    guard()
    with tempfile.TemporaryDirectory(dir=source,prefix="turn-") as tmp,args.ledger.open("x") as log:
        def save(**fields):
            print(json.dumps(fields,separators=(",",":")),file=log,flush=True)
        def attempt(path,action,q,*extra):
            guard()
            row=panel.attempt(exe,path,"sweep_"+action,q,args.deadline,extra,guard)
            if row["status"] or row["timeout"]:
                save(action=action,**row)
                raise RuntimeError("worker failed")
            return row

        folder=Path(tmp)
        raw,data=protocol.fixture(args.case,source,folder,guard)
        require(1<=data["rows"]<=1_000_000,"training limit")
        queries=packet(raw,data["rows"])
        trace,image=folder/"trace",folder/"image"
        trace.write_bytes(encode(queries))
        save(format=protocol.VERSION,binary=disk_panel.sha(exe),boot=panel.boot(),
             revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),
             code={str(p.relative_to(root.parent)):disk_panel.sha(p) for p in sorted(files)},
             compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
             os=platform.system(),kernel=platform.release(),machine=platform.machine(),data=data,
             case=args.case,layout=args.layout,budget=args.budget,seed=SEED,trace=queries,
             trace_sha256=disk_panel.sha(trace),reserve_gib=args.reserve_gib,deadline=args.deadline)
        build=attempt(raw,"build",args.layout,image)
        save(action="build",**build,sha256=disk_panel.sha(image),bytes=image.stat().st_size)
        forecast=protocol.forecast(raw,image,queries,args.budget,args.layout)
        save(action="forecast",**forecast)
        for action,direction in schedule(protocol):
            print(action,direction,flush=True)
            result=attempt(image,action,args.budget,trace,direction or raw)
            save(action=action,direction=direction,**result)
        save(complete=True,binary=disk_panel.sha(exe),boot=panel.boot(),image=disk_panel.sha(image),
             trace=disk_panel.sha(trace),source=disk_panel.sha(raw))


def valid(row):
    require(row["status"]==0 and not row["timeout"] and row["rss"]>0 and
            row["user_s"]>=0 and row["sys_s"]>=0,"process failure")


def replay(path,protocol=STANDARD):
    import hashlib
    head,build,prediction,*runs,end=axis_panel.records(path)
    cap=head["budget"]
    n=head["data"]["rows"]
    require(head["format"]==protocol.VERSION and head["case"] in protocol.CASES
            and head["layout"] in LAYOUTS and cap in protocol.BUDGETS and 0<n<=1_000_000 and head["seed"]==SEED,"study")
    trace=head["trace"]
    require([(r[0],r[1]) for r in trace]==[(i,1) for i in (1,3,5) for _ in range(SAMPLE)]
            +[(i,0) for i in (*range(6),5)] and
            hashlib.sha256(encode(trace)).hexdigest()==end["trace"]==head["trace_sha256"],"packet")
    require(end["complete"] and end["binary"]==head["binary"] and end["boot"]==head["boot"]
            and end["image"]==build["sha256"] and end["source"]==head["data"]["dump_sha256"],"identity")
    valid(build)
    summary,=build["events"]
    require(build["action"]=="build" and summary["rows"]==n and summary["replicas"]==0
            and build["bytes"]==summary["bytes"]==sum(summary[k] for k in ("payload","navigation","framing"))
            and summary["constructor_ns"]>0 and summary["write_ns"]>0,"construction")
    require(prediction["action"]=="forecast" and sum(prediction["widths"].values())==n
            and len(prediction["operations"])==len(trace),"forecast")
    truth={}
    readings=defaultdict(dict)
    for (plan,direction),run in zip(schedule(protocol),runs,strict=True):
        valid(run)
        require((run["action"],run["direction"])==(plan,direction),"plan")
        opened,*events=run["events"]
        require(opened["bytes"]==build["bytes"] and opened["open_ns"]>0,"open")
        indexes=list(range(len(trace)))
        if direction is None:
            expected=[(i,p) for i in indexes for p in protocol.PLANS]
            for (i,p),event in zip(expected,events,strict=True):
                result=event["rows"],event["fold"]
                require((event["index"],event["plan"])==(i,p) and truth.setdefault(i,result)==result,
                        "proof disagreement")
            require(truth[indexes[-1]]==truth[indexes[-2]] and
                    all(truth[j][0]==n for j in indexes[-7:]),"full oracle")
            continue
        if direction=="reverse":
            indexes.reverse()
        for i,entry in zip(indexes,events,strict=True):
            require((entry["index"],entry["plan"])==(i,plan)
                    and (entry["rows"],entry["fold"])==truth[i],"timed output")
            protocol.verify(entry,prediction["operations"][i],cap)
            if direction=="forward":
                readings[i][plan]=entry
            else:
                first=readings[i][plan]
                require({k:v for k,v in first.items() if k!="ns"}==
                        {k:v for k,v in entry.items() if k!="ns"},"unstable counters")
                first["times"]=[first.pop("ns"),entry["ns"]]
    for i,(order,fixed,_) in enumerate(trace):
        protocol.paired(readings[i])
        kind="mask"+str(1<<(order//2)) if fixed else "full" if i<len(trace)-1 else "mask0"
        for step in readings[i].values():
            yield dict(case=head["case"],layout=head["layout"],kind=kind,
                       order=model.ORDERS[order],**step)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger",type=Path)
    cli.add_argument("--replay",action="store_true")
    cli.add_argument("--input",type=Path)
    cli.add_argument("--binary",type=Path)
    cli.add_argument("--case",choices=CASES)
    cli.add_argument("--layout",choices=LAYOUTS,default="anchors")
    cli.add_argument("--budget",type=int,choices=(0,BYTES),default=BYTES)
    cli.add_argument("--reserve-gib",type=int,default=15)
    cli.add_argument("--deadline",type=float,default=180)
    args=cli.parse_args()
    if not args.replay:
        if not all([args.input,args.binary,args.case]) or args.deadline<=0 or args.reserve_gib<0:
            cli.error("need input, binary, case and valid limits")
        capture(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
