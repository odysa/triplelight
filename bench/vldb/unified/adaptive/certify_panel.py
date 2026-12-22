"""Compare bidirectional Boolean transfer on matched archives and duplicate demands."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile

import axis_panel
import certify_check as proof
import disk_panel as disk
import join_model
import panel
from panel import require
import reach_oracle
import reach_panel
import screen_check
import screen_panel

ROOT=Path(__file__).resolve().parent
VERSION="tl-directory-transfer-1"
PORTFOLIO=screen_panel.PORTFOLIO
CASES=(*reach_panel.BLOCK_CASES,"sibling","punctured")
PLANS=proof.MODES+proof.MODES[::-1]


def fixture(case,source,folder):
    if case not in ("sibling","punctured"):
        return reach_panel.fixture(case,source,folder)
    if case=="sibling":
        rows=[(0,7,10),(0,7,20)]
        def fill(s,base,n):
            rows.extend((s,7,base+i) for i in range(n))
        fill(1,6000,126)
        rows.extend((10+(i==3),7,1024+i) for i in range(16))
        fill(12,2000,112)
        fill(20,1024,16)
        fill(22,3000,112)
        for s in range(30,34):
            fill(s,8000+256*s,128)
        rows.extend([(80,7,5000),(81,7,80)])
        fill(82,9500,126)
    else:
        rows=[(s,7,o) for s in range(64) for o in range(64)
              if not (s%4==1 and o==s)]
    path=folder/"rows.bin"
    path.write_bytes(b"".join(struct.pack("<3Q",*r) for r in sorted(rows)))
    return path,dict(rows=len(rows),dump_sha256=disk.sha(path))


def trial(source,case):
    if case!="sibling":
        return reach_oracle.oracle(source,case)
    graph=[defaultdict(list),defaultdict(list)]
    n=0
    for x,p,y in join_model.triples(source):
        require(p==7,"predicate changed")
        graph[0][x].append(y)
        graph[1][y].append(x)
        n+=1
    ordered=[]
    layers=[]
    for i,root in enumerate((0,5000)):
        steps,positive=reach_oracle.bfs(graph[i],root)
        require(5000-root not in positive,"expected negative witness")
        ordered.append(sorted([[root,1+j%(3+2*i)] for j in range(16)]+[[root,1]]))
        layers.append([steps])
    demands=[(s,o,a*b) for s,a in ordered[0] for o,b in ordered[1]]
    packet=dict(schema="sibling-control-1",rows=n,predicate=7,predicate_edges=n,
                outer="left",left=ordered[0],right=ordered[1],distance=[[0]*17 for _ in range(17)],
                pairs=0,positive=0)
    return packet,demands,[(0,0,w) for _,_,w in demands],[[0]],layers,graph


def payload(packet):
    return struct.pack("<QQ",packet["predicate"],0)+b"".join(
        struct.pack("<3Q",s,o,a*b) for s,a in packet["left"] for o,b in packet["right"])


class Certification:
    version=VERSION
    layouts=PORTFOLIO
    plans=PLANS
    fixture=staticmethod(fixture)

    def forecast(self,head,row,src,image,tree,request):
        row["forecast"]=proof.compare(src,tree,head["cap"],request,row["arm"])


def schedule(head,name):
    plans=head["plans"]
    return plans[name] if isinstance(plans,dict) else plans


def agenda(head):
    for case in head["data"]:
        for name in head["portfolio"]:
            yield case,name,"build",None
            for index,method in enumerate(schedule(head,name)):
                yield case,name,method,index


def measure(args,study=None):
    study=study or Certification()
    source=args.input.resolve(strict=True)
    exe=args.binary.resolve(strict=True)
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"disk reserve")

    def attempt(path,arm,parameter,*extra):
        guard()
        return panel.attempt(exe,path,arm,parameter,args.deadline,extra,guard)

    with args.ledger.open("x") as output,tempfile.TemporaryDirectory(dir=source,prefix="proof-") as tmp:
        def save(row):
            print(json.dumps(row,separators=(",",":")),file=output,flush=True)
        tmp=Path(tmp)
        guard()
        paths,meta={},{}
        k=args.cap
        for case in args.cases:
            folder=tmp/case
            folder.mkdir()
            paths[case],meta[case]=study.fixture(case,source,folder)
            require(k<meta[case]["rows"]<=1_000_000,"expected multiple strips within pilot limit")
        files=[*ROOT.rglob("*.rs"),*ROOT.glob("*.py"),
               *(ROOT.parent/(f+".rs") for f in ["contract","operations","permutations"])]
        head=dict(format=study.version,portfolio=study.layouts,plans=study.plans,
                  prices=args.prices,binary=disk.sha(exe),
                  cap=k,data=meta,boot=panel.boot(),os=platform.system(),
                  kernel=platform.release(),machine=platform.machine(),
                  revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                  compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                  code={str(p.relative_to(ROOT.parent)):disk.sha(p) for p in sorted(files)},
                  deadline=args.deadline,reserve_gib=args.reserve_gib)
        save(head)
        image,spill,queries=(tmp/name for name in ("image","spill","queries"))
        spec="b"+"+".join(map(str,args.prices))+f"@occurrences{k}"
        for case,name,task,index in agenda(head):
            src=paths[case]
            n=meta[case]["rows"]
            row=dict(case=case,arm=name,task=task,index=index)
            try:
                if task=="build":
                    print(case,k,name,flush=True)
                    arg=spec if name=="plain" else name+"~"+spec
                    row.update(attempt(src,"stream",arg,spill,image))
                    require(row["status"]==0,"build failed")
                    row.update(image_sha256=disk.sha(image),length=image.stat().st_size,
                               scratch_length=spill.stat().st_size)
                    if name=="plain":
                        tree=screen_check.Tree(src,image,n,k,[])
                        row["audit"]=tree.audit
                        request=trial(src,case)
                        row["packet"]=request[0]
                        queries.write_bytes(payload(request[0]))
                    expected,operation=tree.expected(name)
                    row["model_sha256"]=sha256(expected).hexdigest()
                    require(expected==image.read_bytes(),"different stored directory")
                    row["model"]=operation
                    del expected
                    study.forecast(head,row,src,image,tree,request)
                    row["trace_sha256"]=disk.sha(queries)
                else:
                    row.update(attempt(image,"reach_"+task,queries))
                    if index==len(schedule(head,name))-1:
                        row["image_sha256"]=disk.sha(image)
                        row["trace_sha256"]=disk.sha(queries)
                        image.unlink()
                        spill.unlink()
                        if name==head["portfolio"][-1]:
                            del tree,request
                require(row["status"]==0 and not row["timeout"],"diagnostic failed")
            except Exception as error:
                row["error"]=str(error)
                save(row)
                raise
            save(row)
        save(dict(complete=True,boot=panel.boot(),binary=disk.sha(exe),
                  data={c:disk.sha(p) for c,p in paths.items()}))


def validate_packet(case,data,p):
    require(p["schema"]==("sibling-control-1" if case=="sibling" else "ordered-positive-17-v1")
            and p["rows"]==data["rows"] and p["outer"]=="left","unknown query")
    if case in reach_oracle.PACKETS:
        require(reach_oracle.digest(p)==reach_oracle.PACKETS[case],"training packet")
    require(len(p["left"])==len(p["right"])==len(p["distance"])==17 and
            all(len(r)==17 and all(n>=0 for n in r) for r in p["distance"]),"ordered workload")
    weights=[a*b for _,a in p["left"] for _,b in p["right"]]
    accepted=[17*i+j for i,r in enumerate(p["distance"]) for j,d in enumerate(r) if d]
    require(sum(weights)==1504 and len(accepted)==p["pairs"] and
            sum(weights[i] for i in accepted)==p["positive"],"weighted positions")
    return accepted,sha256(payload(p)).hexdigest()


def verify(row,build,accepted,mass):
    forecast=build["forecast"]
    expected=forecast["methods"][row["task"]]
    return verify_steps(row,expected,forecast["oracle"]["optimum"],accepted,mass)


def verify_steps(row,expected,optimum,accepted,mass):
    event,*rounds=row["events"]
    screen_panel.same(event,expected["summary"],expected["summary"])
    for actual,want in zip(rounds,expected["rounds"],strict=True):
        require(actual==want,f"round {actual} vs {want}")
    require(event["accepted"]==accepted and event["mass"]==mass,"different weighted answer")
    require(optimum<=event["layers"]==2*sum(len(r["selected"]) for r in rounds)<=2*optimum,
            "layer optimum")
    require(event["rounds"]==len(rounds) and 28+sum(r["bytes"] for r in rounds)==
            event["bytes"]==event["images"]+event["directory"] and
            event["reads"]>=event["seeks"]==1+sum(r["blocks"] for r in rounds)
            and event["ns"]>0 and event["peak_children"]>=0,"physical accounting")
    proof_bytes=16*sum(event[k] for k in ("arrivals","inputs","checked","labels"))
    proof_bytes+=8*event["counts"]+512*event["counted"]+event["screen_metadata"]
    require(event["local_read_bytes"]>=proof_bytes and event["surplus"]<=event["implied"]
            and event["implied"]>=event["labels"] and
            not any(event[k] for k in ("words","budget","terminals","tested","entries","thresholds")),
            "logical accounting")
    return proof_bytes


def dominates(later,earlier):
    """Containment across strategies on the same immutable archive."""
    after,*right=later
    before,*left=earlier
    screen_panel.same(after,before,
                      ("arrival_digest","arrivals","layers","mass","accepted","rounds"))
    require(all(after[k]<=before[k] for k in ("bytes","images","directory","leaves","seeks","decoded")),
            "extra read")
    for r,a in zip(right,left,strict=True):
        require(all(r[k]<=a[k] for k in ("bytes","blocks","leaves")),"extra round read")
        screen_panel.same(r,a,("selected","frontier","positions","inserted","reached","exhausted"))


def replay(path):
    head,*rows,footer=axis_panel.records(path)
    require(head["format"]==VERSION and head["portfolio"]==PORTFOLIO and
            tuple(head["plans"])==PLANS and 1<=head["cap"]<=256 and len(head["prices"])==4
            and all(0<=n<65536 for n in head["prices"]),"registered schedule")
    require(footer["complete"] and head["data"] and set(head["data"])<=set(CASES) and
            footer["data"]=={c:d["dump_sha256"] for c,d in head["data"].items()} and
            all(footer[k]==head[k] for k in ("binary","boot")),"identity")
    for row,want in zip(rows,agenda(head),strict=True):
        require(tuple(row[f] for f in ("case","arm","task","index"))==want,"missing attempt")
        case,name,task,index=want
        require(row["status"]==0 and not row["timeout"] and "error" not in row and row["rss"]>0,
                "failed process")
        if task=="build":
            if name=="plain":
                base=row
                accepted,trace=validate_packet(case,head["data"][case],row["packet"])
            build=row
            screen_panel.verify_build(head,row,base)
            require(row["trace_sha256"]==trace and
                    row["forecast"]["oracle"]==base["forecast"]["oracle"],"changed query")
            first={}
            continue
        work=verify(row,build,accepted,base["packet"]["positive"])
        event,*rounds=row["events"]
        if index<len(proof.MODES):
            if index:
                dominates(row["events"],first[PLANS[index-1]]["events"])
            elif name=="plain":
                baseline=row
            else:
                dominates(row["events"],baseline["events"])
                dominates(baseline["events"],row["events"])
            first[task]=row
            continue
        prev,*prior=first[task]["events"]
        fixed={k:v for k,v in event.items() if k not in ("ns","reads","accepted")}
        screen_panel.same(prev,fixed,fixed)
        require(prior==rounds,"changing schedule")
        if index==len(PLANS)-1:
            require(row["trace_sha256"]==trace and row["image_sha256"]==build["image_sha256"],
                    "changed image or request")
        yield dict(case=case,cap=head["cap"],arm=name,method=task,pairs=len(accepted),
                   optimum=build["forecast"]["oracle"]["optimum"],proof_bytes=work,
                   archive=build["length"],peak=max(row["rss"],first[task]["rss"]),
                   times=[prev["ns"],event["ns"]],**fixed)


def arguments(description,cases):
    flags=argparse.ArgumentParser(description=description)
    flags.add_argument("ledger",type=Path)
    flags.add_argument("--binary",type=Path)
    flags.add_argument("--input",type=Path)
    flags.add_argument("--cap",type=int,default=256)
    flags.add_argument("--prices",nargs=4,type=int,default=[1]*4)
    flags.add_argument("--cases",nargs="+",choices=cases,default=["dense","almost","hub"])
    flags.add_argument("--deadline",type=float,default=120.0)
    flags.add_argument("--reserve-gib",type=int,default=15)
    flags.add_argument("--replay",action="store_true")
    args=flags.parse_args()
    if not args.replay:
        require(args.input and args.binary and 0<args.cap<=256 and
                len(set(args.cases))==len(args.cases) and all(0<=n<65536 for n in args.prices),
                "expected binary, input and valid parameters")
    return args


def main():
    args=arguments(__doc__,CASES)
    if not args.replay:
        measure(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
