"""Price paired layer schedules on one shared physical image and weighted trace."""
import argparse
import json
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import tempfile

import disk_panel as disk
import join_panel
import page_check
import panel
from panel import require
import reach_model
import reach_oracle

HERE = Path(__file__).resolve().parent
VERSION = "tl-adaptive-reach-1"
METHODS = ("reach_neighbors","reach_split","reach_exact","reach_density","reach_serial")
CASES = ("chain","dense","almost","hub","ontology","citations")


def fixture(case,root,folder):
    if case in ("ontology","citations","hub"):
        source,_,data = join_panel.fixture(case,root,folder)
        return source,data
    source = folder/"rows.bin"
    with source.open("xb") as raw:
        if case=="chain":
            for i in range(96):
                raw.write(page_check.TRIPLE.pack(i,1,i+1))
        else:
            require(case in ("dense","almost"),"case")
            for i in range(128):
                for j in range(128):
                    if case=="dense" or (i+37*j)%5:
                        raw.write(page_check.TRIPLE.pack(i,1,j))
    return source,dict(rows=source.stat().st_size//24,dump_sha256=disk.sha(source))


def verify(row,build):
    require(row.get("status")==0 and not row["timeout"] and row["rss"]>0 and not row.get("error"),"child")
    case = build["case"]
    packet = build["packet"]
    plan = row["task"]
    cost,*rounds = row["events"]
    forecast = build["forecast"]
    ref = forecast["serial" if plan=="reach_serial" else "matching"]
    metrics = ref["metrics"]
    require(cost["accepted"]==forecast["accepted"] and len(cost["accepted"])==packet["pairs"] and
            cost["mass"]==packet["positive"],"ordered acceptance")
    require(cost["rounds"]==len(rounds)==len(ref["rounds"]),"round count")
    for i,(got,want) in enumerate(zip(rounds,ref["rounds"],strict=True)):
        require(got==want,f"{case} {plan} round {i}: {got} vs {want}")
    keys = ["bytes","seeks","leaves","layers"]
    if plan=="reach_neighbors":
        keys.append("decoded")
        require(not any(cost[k] for k in ("words","terminals","budget","entries","tested")),"unexpected sweep")
    else:
        keys.extend(("entries","terminals","budget"))
        require(cost["decoded"]==0,"unexpected decoding")
    for key in keys:
        require(cost[key]==metrics[key],f"{case} {plan} {key} {cost[key]} vs {metrics[key]}")
    optimum = forecast["oracle"]["optimum"]
    require(optimum<=cost["layers"]<=2*optimum,"layer bound")
    require(cost["ns"]>0 and cost["reads"]>=cost["seeks"] and
            cost["bytes"]==cost["images"]+cost["directory"]<=metrics["separate"]<=metrics["per_label"],
            "archive charges")
    require(cost["entries"]==cost["direct"]+cost["complete"]+cost["pruned"] and
            cost["words"]<=cost["budget"]<=10*cost["terminals"],"coordinate charges")
    if plan=="reach_split":
        require(cost["direct"]==cost["entries"],"unaccounted edges")
    if plan not in ("reach_density","reach_serial"):
        require(cost["thresholds"]==0,"unexpected population test")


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
                source,data = fixture(case,args.input,folder)
                image,spill,trace = (folder/name for name in ("image","spill","trace"))
                row = dict(case=case,task="build",**data)
                try:
                    row.update(panel.attempt(binary,source,"stream",args.mode+str(args.cap),args.deadline,
                                             (spill,image)))
                    require(row["status"]==0,"build")
                    leaves = []
                    row["image_sha256"] = disk.sha(image)
                    row["audit"] = page_check.validate(source,image,data["rows"],args.cap,leaves,0,args.mode)
                    trial = reach_oracle.oracle(source,case)
                    row["packet"] = trial[0]
                    trace.write_bytes(struct.pack("<QQ",trial[0]["predicate"],0)+
                                      b"".join(struct.pack("<3Q",*d) for d in trial[1]))
                    row["trace_sha256"] = disk.sha(trace)
                    row["forecast"] = reach_model.forecast(source,leaves,args.cap,args.mode,trial,serial=True)
                    del trial
                    build = row
                    append(row)
                    for pos,plan in enumerate(METHODS+METHODS[::-1]):
                        row = dict(case=case,task=plan,position=pos)
                        row.update(panel.attempt(binary,image,plan,trace,args.deadline))
                        verify(row,build)
                        append(row)
                    require(disk.sha(image)==build["image_sha256"] and
                            disk.sha(trace)==build["trace_sha256"],"changed image or trace")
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
        packet = build["packet"]
        if case in reach_oracle.PACKETS:
            require(reach_oracle.digest(packet)==reach_oracle.PACKETS[case],"packet")
        expected = [i*17+j for i,r in enumerate(packet["distance"]) for j,d in enumerate(r) if d]
        require(expected==build["forecast"]["accepted"],"acceptance matrix")
        for i,(r,arm) in enumerate(zip(plans,plan,strict=True)):
            require(r["position"]==i and r["task"]==arm and r["case"]==case,"trace")
            verify(r,build)
        _,split,exact,density,_ = [r["events"][0]["words"] for r in plans[:len(METHODS)]]
        require(density<=exact<=split,"plane monotonicity")
        for arm in METHODS:
            pair = [r for r in plans if r["task"]==arm]
            costs = [r["events"][0] for r in pair]
            fixed = {k:v for k,v in costs[0].items() if k not in ("ns","reads")}
            require(all(costs[1][k]==v for k,v in fixed.items()),"changed work")
            ref = build["forecast"]["serial" if arm=="reach_serial" else "matching"]["metrics"]
            yield dict(case=case,plan=arm,optimum=build["forecast"]["oracle"]["optimum"],
                       separate=ref["separate"],per_label=ref["per_label"],pairs=len(fixed.pop("accepted")),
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
