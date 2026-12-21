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
from panel import require

HERE = Path(__file__).resolve().parent
VERSION = "tl-batch-1"
METHODS = ("many_single","many_pages","many_stars")
CASES = (*join_panel.CASES,"fan")


def fixture(case,root,folder):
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
    for key,value in ref[plan].items():
        require(cost[key]==value,f"{key} {cost[key]} vs {value}")
    require(cost["ns"]>0 and cost["reads"]>=cost["seeks"] and
            cost["bytes"]==cost["images"]+cost["directory"],"read cost")
    if plan!="many_single":
        require(cost["bytes"]<=build["events"][0]["image_bytes"] and
                cost["bytes"]<=ref["many_single"]["bytes"],"cover union")
    if plan=="many_stars":
        u = build["audit"]["cuts"]["largest"]
        require(cost["saved_leaves"]<=4*u*cost["unique_stars"],"retention")


def run(args):
    binary = args.binary.resolve(strict=True)
    files = [*HERE.rglob("*.rs"),*HERE.glob("*.py"),HERE.parent/"contract.rs",
             HERE.parent/"operations.rs",HERE.parent/"permutations.rs"]
    head = dict(format=VERSION,cases=args.cases,cap=args.cap,mode=args.mode,deadline=args.deadline,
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
                    build = row
                    append(row)
                    for pos,plan in enumerate(METHODS+METHODS[::-1]):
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
    require(head["format"]==VERSION and tail.get("success") and head["binary"]==tail["binary"]
            and head["boot"]==tail["boot"],"ledger")
    plan = METHODS+METHODS[::-1]
    require(len(rows)==len(head["cases"])*(1+len(plan)),"schedule")
    for case in head["cases"]:
        build,*plans = rows[:1+len(plan)]
        rows = rows[1+len(plan):]
        require(build["task"]=="build" and build["case"]==case and build["status"]==0,"build")
        src, = build["events"]
        require(src["scratch_bytes"]==0 and src["checked"]==build["rows"] and src["mode"]==head["mode"],
                "source")
        answers = build["forecast"]["answers"]
        require(len(answers)==len(build["queries"])>0,"trace")
        for i,(r,arm) in enumerate(zip(plans,plan,strict=True)):
            require(r["position"]==i and r["task"]==arm and r["case"]==case,"trace")
            verify(r,build)
        for arm in METHODS:
            pair = [r for r in plans if r["task"]==arm]
            costs = [r["events"][0] for r in pair]
            fixed = {k:v for k,v in costs[0].items() if k not in ("ns","reads")}
            require(all(costs[1][k]==v for k,v in fixed.items()),"changed work")
            yield dict(case=case,plan=arm,queries=len(answers),witnesses=sum(e["witnesses"] for e in answers),
                       ms=statistics.mean(c["ns"] for c in costs)/1e6,peak=max(r["rss"] for r in pair),**fixed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger",type=Path)
    p.add_argument("--binary",type=Path)
    p.add_argument("--input",type=Path)
    p.add_argument("--cap",type=int,default=256)
    p.add_argument("--mode",choices=["online","auto"],default="auto")
    p.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--replay",action="store_true")
    args = p.parse_args()
    if not args.replay:
        run(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__ == "__main__":
    main()
