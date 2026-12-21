"""Measure a one-read tree join against complete pair-prefix probes."""
import argparse
import json
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import tempfile

import disk_panel as disk
import join_model
import page_check
import panel
from panel import require
import seeded

HERE = Path(__file__).resolve().parent
VERSION = "tl-external-rectangle-1"
ISOLATED = "tl-external-rectangle-2"
PLANS = ("join_repeat","join_forest","join_forest","join_repeat")
ISOLATED_PLANS = ("join_forest","join_peel","join_peel","join_forest")
CASES = ("ontology","citations","seeded","complete","hub")


def fixture(name,root,tmp):
    source = tmp / "rows.bin"
    if name in ("ontology","citations"):
        source,info = panel.training(root/("l4-pilot-"+name))
        rows = info["rows"]
        trace = []
        with source.open("rb") as raw:
            for i in range(10):
                raw.seek(24*(seeded.mix(seeded.SEED+i)%rows))
                s,p,_ = page_check.TRIPLE.unpack(raw.read(24))
                trace.append((s,p,p,p))
    elif name == "seeded":
        rows = 1_000_000
        with source.open("xb") as raw:
            seeded.generate(raw,rows)
        base = seeded.subjects(rows)+1
        trace = [(s,base+i,base+j,base+k)
                 for s in (1,25004,49787) for i,j,k in
                 [(0,0,0),(0,1,1),(2,0,2),(0,1,2)]]
    elif name == "complete":
        rows = 128*4*128
        with source.open("xb") as raw:
            for s in range(128):
                for p in range(4):
                    for o in range(128):
                        raw.write(page_check.TRIPLE.pack(s,p,o))
        trace = [(s,*pqr) for s in (0,127) for pqr in
                 [(0,0,0),(0,1,2),(2,0,2),(3,1,1),(1,5,3)]]
    elif name=="star":
        with source.open("xb") as raw:
            for p in range(3):
                for o in range(0,131072,1<<p):
                    raw.write(page_check.TRIPLE.pack(0,p,o))
        rows = source.stat().st_size//24
        trace = [(0,*pqr) for pqr in [(0,0,0),(0,0,1),(0,1,1),(1,1,0),(2,0,1)]]
    else:
        require(name=="hub","case")
        with source.open("xb") as raw:
            for s in range(512):
                for p in range(2):
                    objects = range(512) if not s else sorted((s+7*i+p)%512 for i in range(12))
                    for o in objects:
                        raw.write(page_check.TRIPLE.pack(s,p,o))
        rows = source.stat().st_size//24
        trace = [(s,*pqr) for s in (0,1,511) for pqr in
                 [(0,0,0),(0,1,1),(1,0,1),(0,0,1)]]
    return source,trace,dict(rows=rows,dump_sha256=disk.sha(source))


def verify(event,ref,plan):
    require(all(event[key]==ref[key] for key in ("sample","rows","witnesses","hash")),"answer")
    require(event["ns"]>0 and event["bytes"]==event["images"]+event["directory"] and
            event["reads"]>=event["seeks"],"meter")
    require(ref["forest"]<=ref["union"]<=ref["repeated"],"cover containment")
    if plan!="join_repeat":
        for k,key in [("bytes","forest"),("leaves","forest_leaves"),("seeks","forest_calls"),
                      ("reused","reused"),("saved_bytes","retained"),("saved_leaves","saved"),
                      ("anchor_leaves","anchors"),("decoded","decoded")]:
            if plan=="join_peel" and key in ("reused","retained","saved"):
                key = "peel_"+key
            require(event[k]==ref[key],f"{k} {event[k]} vs {ref[key]}")
        if plan=="join_peel":
            require(event["self_hits"]==ref["self_hits"],"self witnesses")
        if "deferred" in ref:
            require(event["deferred"]==ref["deferred"],"deferred roots")
    else:
        for k,key in [("bytes","repeated"),("leaves","repeat_leaves"),("seeks","repeat_calls")]:
            require(event[k]==ref[key],f"{k} {event[k]} vs {ref[key]}")
        require(event["decoded"]==ref["decoded"]+ref["middle"], "row decoding")


def run(args):
    binary = args.binary.resolve(strict=True)
    files = [*HERE.rglob("*.rs"),*HERE.glob("*.py"),HERE.parent/"contract.rs",
             HERE.parent/"operations.rs",HERE.parent/"permutations.rs"]
    schedule = ISOLATED_PLANS if args.peel else PLANS
    require(args.peel or "star" not in args.cases,"star schedule")
    head = dict(format=ISOLATED if args.peel else VERSION,cases=args.cases,cap=args.cap,mode=args.mode,deadline=args.deadline,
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
                    refs = list(join_model.oracle(source,queries,leaves))
                    row["forecasts"] = refs
                    append(row)
                    for i,plan in enumerate(schedule):
                        row = dict(case=case,task=plan,position=i)
                        row.update(panel.attempt(binary,image,plan,args.cap,args.deadline,(trace,)))
                        require(row["status"]==0,"read")
                        for e,ref in zip(row["events"],refs,strict=True):
                            verify(e,ref,plan)
                        append(row)
                except Exception as error:
                    row["error"]=f"{type(error).__name__}: {error}"
                    append(row)
                    raise
        append(dict(boot=panel.boot(),binary=disk.sha(binary),success=True))


def replay(path):
    head,*rows,tail = map(json.loads,path.read_text().splitlines())
    require(head["format"] in (VERSION,ISOLATED) and tail.get("success") and head["binary"]==tail["binary"]
            and head["boot"]==tail["boot"],"ledger")
    schedule = ISOLATED_PLANS if head["format"]==ISOLATED else PLANS
    require(len(rows)==len(head["cases"])*(1+len(schedule)),"schedule")
    for case in head["cases"]:
        build,*plans = rows[:1+len(schedule)]
        rows = rows[1+len(schedule):]
        require(build["task"]=="build" and build["case"]==case and build["status"]==0,"build")
        src, = build["events"]
        require(src["scratch_bytes"]==0 and src["checked"]==build["rows"] and src["mode"]==head["mode"],
                "source")
        refs = build["forecasts"]
        require(len(refs)==len(build["queries"])>0,"trace")
        require(all(r["forest"]<=src["image_bytes"] for r in refs),"one image bound")
        for pos,(row,plan) in enumerate(zip(plans,schedule,strict=True)):
            require(row["case"]==case and row["position"]==pos and row["task"]==plan and
                    row["status"]==0 and not row["timeout"] and row["rss"]>0, "process")
            for e,ref in zip(row["events"],refs,strict=True):
                verify(e,ref,plan)
                if plan=="join_peel":
                    s,p,q,r = build["queries"][e["sample"]]
                    u = build["audit"]["cuts"]["largest"]
                    b = 2 if q in (p,r) else 4
                    require(e["saved_leaves"]<=b*u,"retention bound")
                    limit = join_model.deferred_limit(build["audit"]["windows"],u,b)
                    require(e["deferred"]<=limit,"deferred bound")
        for label in schedule[:2]:
            arms = [r for r in plans if r["task"]==label]
            for left,right in zip(arms[0]["events"],arms[1]["events"],strict=True):
                require(all(left[k]==right[k] for k in left if k not in ("ns","reads")),"changed work")
            events = arms[0]["events"]
            metrics = {k:sum(e[k] for e in events) for k in
                       ("bytes","seeks","leaves","decoded","rows","witnesses","projected","reused","deferred")}
            yield dict(case=case,plan=label,samples=len(refs),nonempty=sum(e["rows"]>0 for e in events),
                       union=sum(r["union"] for r in refs),max_retained=max(e["saved_bytes"] for e in events),
                       self_hits=sum(e.get("self_hits",0) for e in events),
                       peak=max(row["rss"] for row in arms),
                       ms=statistics.mean(sum(e["ns"] for e in r["events"]) for r in arms)/1e6,**metrics)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger",type=Path)
    p.add_argument("--binary",type=Path)
    p.add_argument("--input",type=Path)
    p.add_argument("--cap",type=int,default=256)
    p.add_argument("--mode",choices=["online","auto"],default="auto")
    p.add_argument("--cases",nargs="+",choices=(*CASES,"star"),default=CASES)
    p.add_argument("--peel",action="store_true")
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--replay",action="store_true")
    args = p.parse_args()
    if not args.replay:
        run(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__ == "__main__":
    main()
