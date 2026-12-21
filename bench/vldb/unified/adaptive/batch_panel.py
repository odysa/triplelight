"""Compare independent and shared disk joins on identical images."""
import argparse
import json
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import tempfile

import batch_model
import disk_panel as disk
import join_panel
import page_check
import panel
import planes_model
from panel import require
import rank_model
import signature_model
import sweep_model

HERE = Path(__file__).resolve().parent
VERSION = "tl-batch-1"
METHODS = ("many_single","many_pages","many_stars")
SIGNATURES = "tl-batch-2"
SIGNATURE_METHODS = ("many_stars","many_classes","many_cut")
PLANES = "tl-batch-3"
PLANE_METHODS = ("many_stars","many_cut","many_ranks","many_planes")
SWEEP = "tl-batch-4"
RANKS = "tl-batch-5"
SCHEDULES = {VERSION:METHODS,SIGNATURES:SIGNATURE_METHODS,PLANES:PLANE_METHODS,
             SWEEP:("many_stars","many_sweep","many_proof","many_admit"),
             RANKS:("many_admit","many_coalesce","many_hybrid")}
CASES = (*join_panel.CASES,"fan")
SIGNATURE_CASES = (*CASES,"patch")


def fixture(case,root,folder):
    if case=="patch":
        path = folder/"rows.bin"
        trace = []
        with path.open("xb") as f:
            for x in range(128):
                for y in range(16):
                    if (x+5*y)%8==0:
                        f.write(page_check.TRIPLE.pack(x,1,256+y))
            for i in range(8):
                s = 1024+i
                for x in [*range(64),64+i//2,96+i]:
                    f.write(page_check.TRIPLE.pack(s,0,x))
                for y in range(16):
                    if (i+y)%3:
                        f.write(page_check.TRIPLE.pack(s,2,256+y))
                trace.append((s,0,1,2))
        return path,trace,dict(rows=path.stat().st_size//24,dump_sha256=disk.sha(path))
    if case!="fan":
        return join_panel.fixture(case,root,folder)
    path = folder/"rows.bin"
    trace = []
    with path.open("xb") as f:
        for x in range(256):
            for y in range(128):
                if (x+3*y)%11 < 4:
                    f.write(page_check.TRIPLE.pack(x,1,256+y))
        for i in range(64):
            s = 1024+i
            offset = 64+16*(i//8)
            for x in [*range(64),*range(offset,offset+16),192+i]:
                f.write(page_check.TRIPLE.pack(s,0,x))
            for y in range(128):
                f.write(page_check.TRIPLE.pack(s,2,256+y))
            trace.append((s,0,1,2))
    return path,trace,dict(rows=path.stat().st_size//24,dump_sha256=disk.sha(path))


def verify(row,build):
    require(row.get("status")==0 and not row["timeout"] and row["rss"]>0 and not row.get("error"),"child")
    ref = build["forecast"]
    plan = row["task"]
    cost,*answers = row["events"]
    require(answers==ref["answers"],"ordered endpoints")
    check = plan if plan in METHODS else "many_stars"
    for key,value in ref[check].items():
        require(cost[key]==value,f"{key} {cost[key]} vs {value}")
    require(cost["ns"]>0 and cost["reads"]>=cost["seeks"] and
            cost["bytes"]==cost["images"]+cost["directory"],"read cost")
    if plan!="many_single":
        require(cost["bytes"]<=build["events"][0]["image_bytes"] and
                cost["bytes"]<=ref["many_single"]["bytes"],"cover union")
    if check=="many_stars":
        u = build["audit"]["cuts"]["largest"]
        require(cost["saved_leaves"]<=4*u*cost["unique_stars"],"retention")
    if "projection" in build and plan in SIGNATURE_METHODS:
        prices = build["projection"]["prices"]
        actual = cost["projected"]+cost["row_labels"]+cost["column_labels"]
        require(prices[plan]==actual and prices["many_stars"]==cost["baseline"],"projection objective")
        require(prices["many_cut"]<=min(prices.values()),"optimality")
        if plan!="many_cut":
            require(cost["vertices"]==cost["arcs"]==0,"unexpected graph")
    if "words" in build and plan in ("many_ranks","many_planes"):
        for key,value in build["words"][plan].items():
            require(cost[key]==value,f"{key} {cost[key]} vs {value}")
        require(cost["planes"]<=cost["budget"]<=10*cost["terminals"],"plane visits")
        require(cost["vertices"]==cost["arcs"]==0,"unexpected graph")
    if "bound" in build and plan in build["bound"]:
        for key,value in build["bound"][plan].items():
            require(cost[key]==value,f"{key} {cost[key]} vs {value}")
    if "rank" in build and plan!="many_admit":
        for key,value in build["rank"][plan].items():
            require(cost[key]==value,f"{key} {cost[key]} vs {value}")
        for key in ("cap","floor","considered","qualified","measured"):
            require(cost[key]==build["bound"]["many_admit"][key],"changed admission")


def run(args):
    binary = args.binary.resolve(strict=True)
    files = [*HERE.rglob("*.rs"),*HERE.glob("*.py"),HERE.parent/"contract.rs",
             HERE.parent/"operations.rs",HERE.parent/"permutations.rs"]
    version = args.version
    methods = SCHEDULES[version]
    head = dict(format=version,cases=args.cases,cap=args.cap,mode=args.mode,deadline=args.deadline,
                machine=platform.machine(),os=platform.system(),kernel=platform.release(),boot=panel.boot(),
                revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True,cwd=HERE).strip(),
                compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                binary=disk.sha(binary),code={str(p.relative_to(HERE.parent)):disk.sha(p) for p in sorted(files)})
    with args.ledger.open("x") as log:
        def append(row):
            print(json.dumps(row,separators=(",",":")),file=log,flush=True)
        append(head)
        for case in args.cases:
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                source,queries,data = fixture(case,args.input,folder)
                image,spill,trace = (folder/name for name in ("image","spill","trace"))
                trace.write_bytes(b"".join(struct.pack("<4Q",*row) for row in queries))
                row = dict(case=case,task="build",queries=queries,**data)
                try:
                    row.update(panel.attempt(binary,source,"stream",args.mode+str(args.cap),args.deadline,
                                             (spill,image)))
                    require(row["status"]==0,"build")
                    leaves = []
                    row["image_sha256"] = disk.sha(image)
                    row["audit"] = page_check.validate(source,image,data["rows"],args.cap,leaves,0,args.mode)
                    row["forecast"] = batch_model.expected(source,queries,leaves)
                    if version in (SIGNATURES,PLANES):
                        row["projection"] = signature_model.forecast(source,queries,data["rows"],args.cap,args.mode)
                    if version==PLANES:
                        row["words"] = planes_model.forecast(source,queries,data["rows"],args.cap,args.mode)
                    if version in (SWEEP,RANKS):
                        row["bound"] = sweep_model.forecast(source,queries,data["rows"],args.cap,args.mode,leaves)
                    if version==SWEEP:
                        row["bound"]["many_sweep"] = planes_model.forecast(source,queries,data["rows"],args.cap,args.mode)["many_planes"]
                    if version==RANKS:
                        row["rank"] = rank_model.forecast(source,queries,data["rows"],args.cap,args.mode,leaves)
                    build = row
                    append(row)
                    for pos,plan in enumerate(methods+methods[::-1]):
                        row = dict(case=case,task=plan,position=pos)
                        row.update(panel.attempt(binary,image,plan,trace,args.deadline))
                        verify(row,build)
                        append(row)
                    require(disk.sha(image)==build["image_sha256"],"image changed")
                except Exception as error:
                    row["error"]=f"{type(error).__name__}: {error}"
                    append(row)
                    raise
        append(dict(boot=panel.boot(),binary=disk.sha(binary),success=True))


def replay(path):
    head,*rows,tail = map(json.loads,path.read_text().splitlines())
    require(head["format"] in SCHEDULES and tail.get("success") and head["binary"]==tail["binary"]
            and head["boot"]==tail["boot"],"ledger")
    methods = SCHEDULES[head["format"]]
    plan = methods+methods[::-1]
    require(len(rows)==len(head["cases"])*(1+len(plan)),"schedule")
    for case in head["cases"]:
        build,*plans = rows[:1+len(plan)]
        rows = rows[1+len(plan):]
        require(build["task"]=="build" and build["case"]==case and build["status"]==0,"build")
        src, = build["events"]
        require(src["scratch_bytes"]==0 and src["checked"]==build["rows"] and src["mode"]==head["mode"],
                "source")
        answers = build["forecast"]["answers"]
        require(("projection" in build)==(head["format"] in (SIGNATURES,PLANES)),"missing price check")
        require(("words" in build)==(head["format"]==PLANES),"missing word check")
        require(("bound" in build)==(head["format"] in (SWEEP,RANKS)),"missing sweep check")
        require(("rank" in build)==(head["format"]==RANKS),"missing rank check")
        require(len(answers)==len(build["queries"])>0,"trace")
        for i,(r,arm) in enumerate(zip(plans,plan,strict=True)):
            require(r["position"]==i and r["task"]==arm and r["case"]==case,"trace")
            verify(r,build)
        if head["format"]==SWEEP:
            sweep_model.compare(plans[:4])
            sweep_model.compare(plans[4:][::-1])
        if head["format"]==RANKS:
            rank_model.compare(plans[:3],build["rank"])
            rank_model.compare(plans[3:][::-1],build["rank"])
        for arm in methods:
            pair = [r for r in plans if r["task"]==arm]
            costs = [r["events"][0] for r in pair]
            fixed = {k:v for k,v in costs[0].items() if k not in ("ns","reads")}
            require(all(costs[1][k]==v for k,v in fixed.items()),"changed work")
            if "projection" in build and arm in SIGNATURE_METHODS:
                fixed.update(price=build["projection"]["prices"][arm],mixed=build["projection"]["mixed"])
            yield dict(case=case,plan=arm,queries=len(answers),witnesses=sum(e["witnesses"] for e in answers),
                       ms=statistics.mean(c["ns"] for c in costs)/1e6,peak=max(r["rss"] for r in pair),**fixed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger",type=Path)
    p.add_argument("--binary",type=Path)
    p.add_argument("--input",type=Path)
    p.add_argument("--cap",type=int,default=256)
    p.add_argument("--mode",choices=["online","auto"],default="auto")
    p.add_argument("--cases",nargs="+",choices=SIGNATURE_CASES)
    group = p.add_mutually_exclusive_group()
    p.set_defaults(version=VERSION)
    group.add_argument("--cut",dest="version",action="store_const",const=SIGNATURES)
    group.add_argument("--planes",dest="version",action="store_const",const=PLANES)
    group.add_argument("--sweep",dest="version",action="store_const",const=SWEEP)
    group.add_argument("--ranks",dest="version",action="store_const",const=RANKS)
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--replay",action="store_true")
    args = p.parse_args()
    if not args.cases:
        args.cases = SIGNATURE_CASES if args.version!=VERSION else CASES
    if not args.replay:
        run(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__ == "__main__":
    main()
