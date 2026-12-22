"""Compare the exact placement cut, its fully charged moves and known alternatives."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile

from place_design import CASES, HIDDEN, sample
from place_oracle import movement_cost, quote
from turn_points import audit, campaign, model, tx, prior

MODES = ("posting", "subject", "tagged", "independent", "best")
HERE = Path(__file__).resolve().parent


def data(probes):
    return b"".join(struct.pack("<IIB",*r) for r in probes)


def ceiling(n,q,size):
    lines = (n*(n-1).bit_length()+511)//512
    count = n+lines+2
    words = 8*((n+63)//64)
    graph = 24*count + 48*(3*n+lines) + words + lines
    analysis = words + 8*((lines+63)//64) + 8*n + graph
    return size + (16 << 20) + q*12 + analysis


def lineage(worker,hidden):
    names = ("place_design.py", "place_oracle.py", "place_points.py", "turn_closure.py",
             "turn_oracle.py", "turn_points.py", "transfer_points.py", "native_points.py",
             "universal_points.py", "sweep_points.py", "head_pairs/audit.py", "head_pairs/campaign.py")
    return dict(schema="closure-1",hidden=hidden,worker=worker,
                scripts={name:audit.digest(HERE/name) for name in names})


def setup(rows,requests):
    n,s,p = [max(x,1) for x in prior.ps.profile(rows)[0]]
    direct = tx.source(rows,"spo")
    raw = data(requests)
    return ((n,s,p),direct,raw,hashlib.sha256(direct).hexdigest(),hashlib.sha256(raw).hexdigest())


def exercise(entry,worker,folder):
    rows,requests,repeat = sample(entry["graph"])
    caps,direct,raw,source,trace = setup(rows,requests)
    path = folder / "spo"
    path.write_bytes(direct)
    image = folder / "image"
    calls = entry["cases"]
    tx.invoke(calls,"build",worker,"native",path,"-",image,*caps,
              *model.ceiling(*caps),feed=tx.source(rows,"pos"))
    entry.update(source=source, trace=trace, image=audit.digest(image), n=len(rows),
                 records=len(requests), repeats=repeat)
    bound = ceiling(caps[0],len(requests),image.stat().st_size)
    for mode in MODES:
        campaign.check_space(folder)
        try:
            tx.invoke(calls,mode,worker,"place",image,*caps,len(requests),repeat,
                      bound,mode,feed=raw)
        except (OSError,ValueError) as e:
            calls.setdefault(mode,{})["error"] = tx.description(e)
    if audit.digest(path)!=source or audit.digest(image)!=entry["image"]:
        raise ValueError("input changed")


def run(args):
    meta = lineage(audit.digest(args.worker),args.hidden)
    with args.ledger.open("x") as out:
        def put(entry):
            print(json.dumps(entry,separators=(",",":")),file=out,flush=True)
        put(dict(start=campaign.now(),meta=meta))
        for name in HIDDEN if args.hidden else CASES:
            current = dict(graph=name,cases={})
            try:
                campaign.check_space(args.ledger.parent)
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as folder:
                    exercise(current,args.worker,Path(folder))
            except (ValueError,OSError,KeyError,TypeError,IndexError) as e:
                current["error"]=tx.description(e)
            put(dict(current,rss=tx.memory()))
        if lineage(audit.digest(args.worker),args.hidden)!=meta:
            raise ValueError("changed binary")
        put(dict(finish=campaign.now()))

def verify(entry):
    name = entry["graph"]
    rows,requests,repeat = sample(name)
    caps,_,_,source,trace = setup(rows,requests)
    n,q = len(rows),len(requests)
    if (entry["source"],entry["trace"],entry["n"],entry["records"],entry["repeats"]) != (
            source,trace,n,q,repeat):
        raise ValueError("fixture changed")
    calls = entry["cases"]
    if list(calls) != ["build",*MODES] or not 0<entry["rss"]<audit.RSS:
        raise ValueError("driver or missing stages")
    for case in calls.values():
        if case["status"] or not 0<case["rss"]<audit.RSS:
            raise ValueError("unfunded worker")
    old = calls["build"]["bill"]
    size = old["bytes"]
    bound = ceiling(caps[0],q,size)
    expect = quote(rows,requests,repeat)
    line_count = expect.pop("applied_lines")
    best = min(MODES[:3],key=expect.get)
    lead = calls["best"]["bill"]
    for trial in MODES:
        c = calls[trial]["bill"]
        route = best if trial=="best" else trial
        model.expect(c,rows=n,bytes=size,verified=1,restored=size,vectors=bound,
                     order=MODES.index(route),probes=q*repeat,trace=12*q,
                     replay=12*q*repeat,applied=expect[route],
                     check_reads=lead["check_reads"],**expect)
        if c["data_peak"]+size+(16<<20)>bound or c["planner_peak"]>c["data_peak"]:
            raise ValueError("memory")
        moves = [{key:c[key+str(i)] for key in (
            "turn_reads","writes","tag_reads","tag_writes","scratch_reads",
            "scratch_writes","lines","tag_lines")} for i in (0,1)]
        amount = sum(map(movement_cost,moves))+c["reads"]+c["selector"]
        if c["applied"]!=amount or c["lines0"]!=c["lines1"] or c["writes0"]!=c["writes1"]:
            raise ValueError("cost accounting")
        if trial=="tagged" and c["lines0"]!=line_count:
            raise ValueError("exact minimum dirty lines")
    planning = lead["planner_reads"]+lead["planner_vectors"]
    baseline = min(expect["posting"],expect["subject"])
    advantage = baseline-lead["applied"]
    use = "never" if advantage<=0 else str(planning//advantage+1)
    print(name,n,q,repeat,*[expect[key] for key in MODES[:4]],best,
          advantage,planning,planning-advantage,use,lead["data_peak"],calls["best"]["rss"])
    return (name,expect["groups"],expect["positive"],expect["forced"],
            expect["selected"],lead["arcs"],lead["visits"],lead["searches"],
            lead["reads"],lead["selector"],lead["writes0"],lead["lines0"],
            lead["check_reads"],size,entry["rss"])


def inspect(path):
    first,*body,end = map(json.loads,path.read_text().splitlines())
    meta = first["meta"]
    if lineage(meta["worker"],meta["hidden"])!=meta or not end["finish"]:
        raise ValueError("lineage")
    print("graph n q k posting subject tagged independent choice saving planning net_debit reuse peak rss")
    reports = []
    for graph,entry in zip(HIDDEN if meta["hidden"] else CASES,body,strict=True):
        if graph!=entry["graph"]:
            raise ValueError("wrong graph")
        if "error" in entry or any("error" in c for c in entry["cases"].values()):
            print(graph,"failure",entry.get("error","call"))
        else:
            reports.append(verify(entry))
    print("graph groups positive forced selected arcs visits searches reads selector stores lines check image driver")
    for receipt in reports:
        print(*receipt)
    print("graphs",len(body),"failed",len(body)-len(reports))
    if len(reports)!=len(body):
        raise ValueError("one or more workers failed")

def smoke(worker):
    from turn_points import synthetic
    rows = synthetic("all-gaps")
    p = sorted(range(len(rows)),key=lambda i:(rows[i][1],rows[i][2],rows[i][0]))
    probes = [(y,x,1) if x%3 else (x,y,0) for x,y in enumerate(p)]
    prediction = quote(rows,probes,15)
    prediction.pop("applied_lines")
    caps,direct,raw,_,_ = setup(rows,probes)
    with tempfile.TemporaryDirectory() as folder:
        path,image = Path(folder)/"spo",Path(folder)/"image"
        path.write_bytes(direct)
        model.run(worker,"native",path,"-",image,*caps,*model.ceiling(*caps),feed=tx.source(rows,"pos"))
        bound = ceiling(caps[0],len(probes),image.stat().st_size)
        args = [worker,"place",image,*caps,len(probes),15]
        model.run(*args,bound-1,"best",feed=b"",failure="insufficient placement allowance")
        model.run(*args,bound,"best",feed=raw[:-1],failure="UnexpectedEof")
        model.run(*args,bound,"best",feed=raw+b"x",failure="extra trace bytes")
        model.run(*args,bound,"best",feed=raw[:8]+bytes([3])+raw[9:],failure="unknown probe direction")
        for policy in MODES:
            c = model.run(*args,bound,policy,feed=raw)
            model.expect(c,vectors=bound,verified=1,**prediction)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger",type=Path)
    cli.add_argument("--worker",type=Path)
    cli.add_argument("--hidden",action="store_true")
    args = cli.parse_args()
    if args.worker:
        smoke(args.worker)
        run(args)
    elif args.hidden:
        cli.error("--hidden requires --worker")
    inspect(args.ledger)


if __name__=="__main__":
    main()
