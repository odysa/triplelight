"""Compare full ordered scans on a single byte-identical grid image."""
import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

import axis_panel
import disk_panel
from disk_panel import sha
import page_check
import panel
from panel import require
import residual_check as model

ROOT=Path(__file__).resolve().parent


def schedule():
    # Each order is visited in both arm sequences, in fresh processes.
    for delta in (1,-1):
        for i in range(6)[::delta]:
            for arm in model.PLANS[::delta]:
                yield i,arm,delta


def checked(mode,factor,cap):
    require(0<cap<1<<32,"strip cap")
    if mode=="fixed":
        require(factor>0 and factor&(factor-1)==0,"fixed power of two")
        return f"grid{cap}x{factor}"
    require(mode in model.DYNAMIC and not factor,"adaptive factor")
    return f"{mode}{cap}"


def capture(args):
    layout=checked(args.mode,args.factor,args.cap)
    exe=args.binary.resolve(strict=True)
    source=args.input.resolve(strict=True)
    files=[*ROOT.rglob("*.rs"),*ROOT.glob("*.py"),
           *(ROOT.parent/(s+".rs") for s in ("contract","operations","permutations"))]
    def guard():
        require(shutil.disk_usage(source).free>=args.reserve_gib<<30,"reserved space")
    guard()
    with tempfile.TemporaryDirectory(dir=source,prefix="grid-hold-") as tmp,args.ledger.open("x") as ledger:
        def save(**items):
            print(json.dumps(items,separators=(",",":")),file=ledger,flush=True)
        def invoke(path,arm,value,*extra):
            guard()
            run=panel.attempt(exe,path,arm,value,args.deadline,extra,guard)
            if run["status"] or run["timeout"]:
                save(action=arm,**run)
                raise RuntimeError("failed worker")
            return run

        folder=Path(tmp)
        raw,data=model.fixture(args.case,source,folder,guard)
        n=data["rows"]
        cap=args.cap
        require(cap<n<=1_000_000,"use a bounded multi-strip fixture")
        save(format=model.VERSION,case=args.case,data={args.case:data},cap=cap,mode=args.mode,
             factor=args.factor,layout=layout,deadline=args.deadline,reserve_gib=args.reserve_gib,
             revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
             compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
             code={str(p.relative_to(ROOT.parent)):sha(p) for p in sorted(files)},
             boot=panel.boot(),binary=sha(exe),os=platform.system(),kernel=platform.release(),
             machine=platform.machine())
        scratch,image=folder/"scratch",folder/"image"
        build=invoke(raw,"stream",layout,scratch,image)
        leaves=[]
        audit=page_check.validate(raw,image,n,cap,leaves,args.factor,args.mode)
        guard()
        forecasts=model.forecast(raw,leaves,n,cap,args.mode,args.factor)
        bounds=[disk_panel.predict(leaves,n,cap,cap,i,args.factor,None,audit.get("cuts")) for i in range(6)]
        save(case=args.case,task="build",image_sha256=sha(image),length=image.stat().st_size,
             scratch_length=scratch.stat().st_size,audit=audit,predictions={str(cap):bounds},
             holds=forecasts,**build)
        save(case=args.case,task="truth",**invoke(raw,"truth",n))
        for order,arm,delta in schedule():
            save(case=args.case,task="scan",arm=arm,order=order,direction=delta,batch=cap,
                 **invoke(image,arm,order,str(cap)))
        save(complete=True,boot=panel.boot(),binary=sha(exe),image=sha(image),source=sha(raw))


def replay(path):
    head,build,truth,*scans,end=axis_panel.records(path)
    case=head["case"]
    cap=head["cap"]
    meta=head["data"][case]
    require(head["format"]==model.VERSION and case in model.CASES and cap<meta["rows"]<=1_000_000,
            "experiment")
    require(head["layout"]==checked(head["mode"],head["factor"],cap),"layout")
    require(end==dict(complete=True,binary=head["binary"],source=meta["dump_sha256"],
                      image=build["image_sha256"],boot=head["boot"]),"identity")
    images,hashes={},{}
    for row,task in ((build,"build"),(truth,"truth")):
        require((row["case"],row["task"])==(case,task),"preamble")
        disk_panel.check(head,row,images,hashes)
    require(len(build["holds"])==6 and len(hashes)==6,"order coverage")
    baseline,seen,results={},{},{}
    for row,(i,arm,delta) in zip(scans,schedule(),strict=True):
        require((row["case"],row["task"],row["order"],row["batch"],row["arm"],row["direction"])==
                (case,"scan",i,cap,arm,delta),"schedule")
        disk_panel.check(head,row,images,hashes)
        event,=row["events"]
        model.verify(i,arm,event,build["holds"][i])
        stable={k:v for k,v in event.items() if k not in ("ns","storage_bytes")}
        common={k:v for k,v in stable.items() if not k.startswith("hold_") and k!="peak_queue_bytes"}
        require(common==baseline.setdefault(i,common),"changed read or work schedule")
        require(stable==seen.setdefault((i,arm),stable),"reversed pair")
        item=results.setdefault((i,arm),dict(order=i,arm=arm,times=[],rss=[],counters=stable))
        item["times"].append(event["ns"])
        item["rss"].append(row["rss"])
    require(len(results)==36,"coverage")
    for item in results.values():
        require(len(item["times"])==2,"pair")
        yield item


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger",type=Path)
    cli.add_argument("--replay",action="store_true")
    cli.add_argument("--binary",type=Path)
    cli.add_argument("--input",type=Path)
    cli.add_argument("--mode",choices=("fixed",*model.DYNAMIC),default="auto")
    cli.add_argument("--factor",type=int,default=0)
    cli.add_argument("--cap",type=int,default=256)
    cli.add_argument("--case",choices=model.CASES)
    cli.add_argument("--deadline",type=float,default=180)
    cli.add_argument("--reserve-gib",type=int,default=15)
    args=cli.parse_args()
    if not args.replay:
        if not all([args.binary,args.input,args.case]) or args.deadline<=0 or args.reserve_gib<0:
            cli.error("need binary, input, case and valid limits")
        capture(args)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
