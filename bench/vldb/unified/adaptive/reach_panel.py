"""Price paired layer schedules on one shared physical image and weighted trace."""
import argparse
import json
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import tempfile

import block_model
import disk_panel as disk
import join_panel
import joint_model
import page_check
import panel
from panel import require
import reach_model
import reach_oracle
import route_model

HERE = Path(__file__).resolve().parent
VERSION = "tl-adaptive-reach-1"
METHODS = ("reach_neighbors","reach_split","reach_exact","reach_density","reach_serial")
CASES = ("chain","dense","almost","hub","ontology","citations")
BLOCKS = "tl-adaptive-reach-2"
BLOCK_METHODS = ("reach_cache","reach_pair","reach_shared","reach_packed")
DELAYED = "tl-adaptive-reach-3"
DELAYED_METHODS = ("reach_shared","reach_prune","reach_choose","reach_forced","reach_fold")
JOINT = "tl-adaptive-reach-4"
JOINT_METHODS = ("joint_cache","joint_delay","joint_layer","joint_label","joint_line","joint_exact")
ROUTE="tl-adaptive-reach-5"
ROUTE_METHODS=("route_local","route_handles","route_links","route_packed")
SELECTIVE="tl-adaptive-reach-6"
PAID_METHODS=("route_local","route_handles","route_links",*route_model.RATES)
SCHEDULES={SELECTIVE:PAID_METHODS,ROUTE:ROUTE_METHODS,VERSION:METHODS,BLOCKS:BLOCK_METHODS,DELAYED:DELAYED_METHODS,JOINT:JOINT_METHODS}
PHYSICAL={BLOCKS:("cache","pair","shared"),DELAYED:("shared","prune","choose","forced")}
BLOCK_CASES = (*CASES,"equal","unequal","varying")


def fixture(case,root,folder):
    if case in ("ontology","citations","hub"):
        source,_,data = join_panel.fixture(case,root,folder)
        return source,data
    source = folder/"rows.bin"
    with source.open("xb") as raw:
        if case in ("equal","unequal","varying"):
            for group in range(16):
                s = group * 8192
                y = s + 1048576
                outer = {"equal":2048,"unequal":3584,"varying":256*(group%15+1)}[case]
                for j in range(outer):
                    raw.write(page_check.TRIPLE.pack(s,1,y+j))
                for i in range(1,4097-outer):
                    raw.write(page_check.TRIPLE.pack(s+i,1,y))
        elif case=="chain":
            for i in range(96):
                raw.write(page_check.TRIPLE.pack(i,1,i+1))
        else:
            require(case in ("dense","almost"),"case")
            for i in range(128):
                for j in range(128):
                    if case=="dense" or (i+37*j)%5:
                        raw.write(page_check.TRIPLE.pack(i,1,j))
    return source,dict(rows=source.stat().st_size//24,dump_sha256=disk.sha(source))


def verify_blocks(plan,cost,rounds,forecast):
    arm = {"reach_packed":"shared","reach_fold":"choose","joint_delay":"choose",
           "joint_exact":"line"}.get(plan,plan.split("_",1)[1])
    if plan in ROUTE_METHODS or plan in PAID_METHODS:
        arm="label"
        route_model.verify(plan,cost,forecast)
    ref = forecast[arm]
    require(len(rounds)==len(ref["rounds"]),"round count")
    for i,(actual,expected) in enumerate(zip(rounds,ref["rounds"],strict=True)):
        require(actual==expected,f"{plan} stage {i} {actual} vs {expected}")
    measured = cost["bytes"]-28
    oracle = forecast["oracle"]
    best = oracle["optimum"]
    require(oracle["forced"]<=best<=measured and len(rounds)==cost["rounds"],"physical optimum")
    require(sum(r["paid"] for r in rounds)==measured and
            sum(r["opened"] for r in rounds)+1==cost["seeks"],"unpaid file reads")
    require(cost["ns"]>0 and cost["reads"]>=cost["seeks"] and
            cost["bytes"]==cost["images"]+cost["directory"],"file accounting")
    if plan in JOINT_METHODS or plan in ROUTE_METHODS or plan in PAID_METHODS:
        require(forecast["pure"]["total"]==best,"archive optimum disagrees")
        positions=sum(r["positions"] for r in rounds)
        work=sum(r["work"] for r in rounds)
        weight,terms=joint_model.RATES.get(arm,(0,False))
        require(work==weight*(positions if terms else cost["layers"]),"layer price")
        measured+=work
        if arm in joint_model.RATES:
            best=forecast["combined"][arm]["total"]
            require(best<=measured,"mixed optimum")
    if arm!="cache":
        dual = sum(r["dual"] for r in rounds)
        forced = sum(r["forced"] for r in rounds)
        require(measured+rounds[-1]["residual"]==2*dual-forced and
                measured<=2*dual<=2*best,"invalid block lower bound")
        require(forced<=oracle["forced"],"impossible forced purchases")
    metrics = ref["metrics"]
    transfer = plan in ("reach_packed","reach_fold","joint_exact","route_packed")
    handles = plan in ("route_handles","route_links")
    for k,value in metrics.items():
        expected=0 if (k=="decoded" and (transfer or handles)) or (k in ("entries","budget","terminals") and not transfer) else value
        if k=="decoded" and plan in route_model.RATES:
            expected-=cost["ranks"]
        require(cost[k]==expected,f"{k} {cost[k]} versus {expected}")
    require(cost["entries"]==cost["direct"]+cost["complete"]+cost["pruned"] and
            cost["words"]<=cost["budget"]<=10*cost["terminals"],"coordinate charges")


def verify(row,build):
    require(row.get("status")==0 and not row["timeout"] and row["rss"]>0 and not row.get("error"),"child")
    case = build["case"]
    packet = build["packet"]
    plan = row["task"]
    cost,*rounds = row["events"]
    forecast = build["forecast"]
    require(cost["accepted"]==forecast["accepted"] and len(cost["accepted"])==packet["pairs"] and
            cost["mass"]==packet["positive"],"ordered acceptance")
    if plan not in METHODS:
        verify_blocks(plan,cost,rounds,forecast)
        return
    ref = forecast["serial" if plan=="reach_serial" else "matching"]
    metrics = ref["metrics"]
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
    methods = SCHEDULES[args.version]
    head = dict(format=args.version,cases=args.cases,cap=args.cap,mode=args.mode,deadline=args.deadline,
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
                    if args.version in (JOINT,ROUTE,SELECTIVE):
                        routes=route_model.AxisRoutes() if args.version==ROUTE else None
                        if args.version==SELECTIVE:
                            routes=route_model.PaidRoutes(source,data["rows"],trial[0]["predicate"],args.cap,args.mode)
                        row["forecast"] = joint_model.forecast(source,leaves,args.cap,args.mode,trial,routes)
                    elif args.version in PHYSICAL:
                        row["forecast"] = block_model.forecast(source,leaves,args.cap,args.mode,trial,PHYSICAL[args.version])
                    else:
                        row["forecast"] = reach_model.forecast(source,leaves,args.cap,args.mode,trial,serial=True)
                    del trial
                    build = row
                    append(row)
                    for pos,plan in enumerate(methods+methods[::-1]):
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
        packet = build["packet"]
        if case in reach_oracle.PACKETS:
            require(reach_oracle.digest(packet)==reach_oracle.PACKETS[case],"packet")
        expected = [i*17+j for i,r in enumerate(packet["distance"]) for j,d in enumerate(r) if d]
        require(expected==build["forecast"]["accepted"],"acceptance matrix")
        for i,(r,arm) in enumerate(zip(plans,plan,strict=True)):
            require(r["position"]==i and r["task"]==arm and r["case"]==case,"trace")
            verify(r,build)
        if head["format"]==VERSION:
            _,split,exact,density,_ = [r["events"][0]["words"] for r in plans[:len(METHODS)]]
            require(density<=exact<=split,"plane monotonicity")
        if head["format"]==SELECTIVE:
            local = plans[0]["events"][0]
            for r in plans:
                if r["task"] in route_model.RATES:
                    c = r["events"][0]
                    require(c["local_read_bytes"]+c["floor"]-c["setup"]<=local["local_read_bytes"],
                            "local index read guarantee")
        for arm in methods:
            pair = [r for r in plans if r["task"]==arm]
            costs = [r["events"][0] for r in pair]
            fixed = {k:v for k,v in costs[0].items() if k not in ("ns","reads")}
            require(all(costs[1][k]==v for k,v in fixed.items()),"changed work")
            if head["format"]==VERSION:
                ref = build["forecast"]["serial" if arm=="reach_serial" else "matching"]["metrics"]
                fixed.update(separate=ref["separate"],per_label=ref["per_label"])
            else:
                epochs = pair[0]["events"][1:]
                fixed.update(dual=sum(e["dual"] for e in epochs),forced=sum(e["forced"] for e in epochs),
                             residual=epochs[-1]["residual"],minimum=build["forecast"]["oracle"]["forced"],
                             visited=sum(e["visited"] for e in epochs),executed=sum(e["executed"] for e in epochs))
                if head["format"] in (JOINT,ROUTE,SELECTIVE):
                    terms=sum(e["positions"] for e in epochs)
                    bills={k:fixed["bytes"]-28+w*(terms if by_size else fixed["layers"])
                           for k,(w,by_size) in joint_model.RATES.items()}
                    best={k:v["total"] for k,v in build["forecast"]["combined"].items()}
                    require(all(bills[k]>=best[k] for k in bills),"control below optimum")
                    fixed.update(positions=terms,prices=bills,optimal=best)
            yield dict(case=case,plan=arm,optimum=build["forecast"]["oracle"]["optimum"],
                       pairs=len(fixed.pop("accepted")),
                       ms=statistics.mean(c["ns"] for c in costs)/1e6,peak=max(r["rss"] for r in pair),**fixed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger",type=Path)
    p.add_argument("--binary",type=Path)
    p.add_argument("--input",type=Path)
    p.add_argument("--cap",type=int,default=256)
    p.add_argument("--mode",choices=["online","auto"],default="auto")
    p.add_argument("--cases",nargs="+",choices=BLOCK_CASES)
    group = p.add_mutually_exclusive_group()
    p.set_defaults(version=VERSION)
    group.add_argument("--blocks",dest="version",action="store_const",const=BLOCKS)
    group.add_argument("--delayed",dest="version",action="store_const",const=DELAYED)
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--replay",action="store_true")
    group.add_argument("--joint",dest="version",action="store_const",const=JOINT)
    group.add_argument("--route",dest="version",action="store_const",const=ROUTE)
    group.add_argument("--selective",dest="version",action="store_const",const=SELECTIVE)
    args = p.parse_args()
    if not args.cases:
        args.cases = CASES if args.version==VERSION else BLOCK_CASES
    if not args.replay:
        run(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__ == "__main__":
    main()
