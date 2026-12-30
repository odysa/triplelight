"""Package closed page trials and recover both stages from compact public evidence."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import delta
import report
import release as src
from release import KIT, SEAL, MARGIN_PIN, ROOT, need, read, pin, write, verified, sha, manifest

HISTORICAL="EVIDENCE.sha256"
PHASES=("trace","time")
RC=set("budget_s killed started_ns exit peak_bytes user_us system_us minor major ended_ns".split())
ERRORS=set(("ValueError RuntimeError TimeoutError FileNotFoundError OSError FileExistsError "
            "MemoryError KeyboardInterrupt PermissionError TypeError KeyError AssertionError other").split())


def encode(obj):
    return (json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode("ascii")


def decode(raw):
    obj=json.loads(raw)
    need(encode(obj)==raw,"canonical metadata")
    return obj


def scalar_receipts(trial,stage,data):
    pre=decode(data["admission.json"])
    post=decode(data["rehash.json"])
    return dict(pre=pre,post=post,jobs={key:decode(data[key+".rc"]) for key,a in trial.schedule(stage)})


def validate(trial,stage,receipt):
    need(set(receipt)=={"pre","post","jobs"},"worker receipts")
    jobs=receipt["jobs"]
    need(set(jobs)=={k for k,a in trial.schedule(stage)},"schedule")
    for rc in jobs.values():
        need(set(rc)==RC and rc["killed"] is False and all(
            type(rc[k]) is int and rc[k]>=0 for k in RC-{"killed"}),"wait4 fields")
        trial.io.validate(rc,900)
    for key in ("pre","post"):
        item=receipt[key]
        need(set(item)=={"ns","files"} and type(item["ns"]) is int and item["ns"]>0,
             "receipt times")
        files=item["files"]
        need(set(files)=={"seg","worker","raw","policy"},"admitted names")
        for size,mark,allocated in files.values():
            need(type(size) is int and size>0 and type(allocated) is int and allocated>=0
                 and allocated%512==0 and pin(mark),"admission")
    need(receipt["pre"]["files"]==receipt["post"]["files"],"rehash")


def check_failure(trial,item):
    need(set(item)=={"stage","seal","error","manifest"} and item["stage"] in PHASES
         and item["error"] in ERRORS,"incomplete stage")
    body=item["manifest"].encode("ascii")
    entries=src.names(body,item["seal"])
    allowed=(trial.FILES|trial.base.REAL|{"failure.json"})-{HISTORICAL}
    for key,a in trial.schedule(item["stage"]):
        allowed.update(key+t for t in (".tsv",".err",".rc"))
    need("failure.json" in entries and entries.keys()<=allowed and list(entries)==sorted(entries),
         "private or unknown failure member")


def failure(trial,stage,path,mark):
    path=src.physical(Path(path))
    name="INCOMPLETE.sha256"
    body=read(path/name,1<<20)
    entries=src.names(body,mark)
    info=dict(stage=stage,seal=mark,error="other",manifest=body.decode("ascii"))
    check_failure(trial,info)
    src.closed(path,set(entries)|{name})
    for key,digest in entries.items():
        file=src.physical(path/key)
        st=file.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_size<=320<<20,"failed member type or size")
        h=sha256()
        with file.open("rb") as f:
            while piece:=f.read(1<<20):
                h.update(piece)
        need(h.hexdigest()==digest,"failed member drift")
    raw=read(path/"failure.json",1<<20)
    need(sha(raw)==entries["failure.json"],"failure changed")
    error=decode(raw)["error"]
    info["error"]=error if error in ERRORS else "other"
    return info


def context(args,work):
    code=work/"code"
    src.restore(args.source_pin,args.margin_source,code)
    sys.path.insert(0,str(code/"pageexec1281/src"))
    import trial
    trial.source(KIT)
    # Verify the externally trusted companion commitment before invoking its
    # verifier. It checks geometry, reconstructs its stages and keeps IDs out.
    data=verified(args.margin_evidence,args.margin_pin)
    meta=decode(data["receipts.json"])
    need(meta["source"]==MARGIN_PIN,"margin version")
    del data
    base=work/"margin"
    subprocess.run([sys.executable,"-IBS","-Werror",str(args.margin_evidence/"release.py"),
                    "restore",args.margin_pin,str(base),str(args.margin_source)],
                   stdout=subprocess.DEVNULL,check=True)
    refs={k:pin(meta["stages"][k]) for k in ("hist","plan","trace")}
    for key in ("hist","trace"):
        need(sha(read(base/key/HISTORICAL))==refs[key],"original stage")
    need(sha(read(base/"plan/summary.json"))==refs["plan"],"solver")
    header=dict(protocol="page-replay-01",source=args.source_pin,margin_source=MARGIN_PIN,
                margin=args.margin_pin,base=refs)
    return trial,header,base


def recover(trial,header,base,meta,physical,clocks,out):
    need(set(meta)==set(header)|{"pins","stages","failed"} and
         all(meta[k]==v for k,v in header.items()),"wrong parent or protocol")
    need(set(meta["stages"])==set(meta["pins"])==set(PHASES),"stage roster")
    seen=set()
    for item in meta["failed"]:
        check_failure(trial,item)
        need(item["seal"] not in seen,"duplicate rejection")
        seen.add(item["seal"])
    original=verified(base/"trace",header["base"]["trace"],HISTORICAL)
    trace=delta.recover(trial,original,physical,clocks)
    reports={}
    out.mkdir(mode=0o700)
    prior=reference=None
    inputs=(str(base/"hist"),header["base"]["hist"],str(base/"plan"),header["base"]["plan"])
    for stage in PHASES:
        folder=out/stage
        folder.mkdir(mode=0o700)
        trial.admit(folder,"real",inputs)
        receipt=meta["stages"][stage]
        validate(trial,stage,receipt)
        files=receipt["pre"]["files"]
        reg=trial.register(KIT,folder,"real",stage,files["worker"][1],files["raw"][1],reference)
        if prior is not None:
            trial.compare(reg,prior)
        write(folder/"registration.json",encode(reg))
        for key,name in (("pre","admission.json"),("post","rehash.json")):
            write(folder/name,encode(receipt[key]))
        for key,a in trial.schedule(stage):
            write(folder/(key+".err"),b"")
            write(folder/(key+".rc"),encode(receipt["jobs"][key]))
            write(folder/(key+".tsv"),trace[stage][key+".tsv"])
        prior=trial.derive(folder,reg,prior)
        write(folder/"report.json",encode(prior))
        reference=trial.io.close(folder)
        need(reference==pin(meta["pins"][stage]),"nonidentical "+stage)
        reports[stage]=prior
    return report.render(trial,meta,trace["trace"],reports)


def publish(args,work,trial,header,base):
    original={k:verified(getattr(args,k),getattr(args,k+"_seal"),HISTORICAL) for k in PHASES}
    receipts={k:scalar_receipts(trial,k,v) for k,v in original.items()}
    meta=dict(**header,pins={k:getattr(args,k+"_seal") for k in PHASES},stages=receipts,
              failed=[failure(trial,*f) for f in args.failed])
    physical,clocks=delta.compact(trial,original["trace"],original["time"])
    packed={"receipts.json":encode(meta),"panels.tsv.gz":delta.pack(physical),
            "clocks.tsv.gz":delta.pack(clocks)}
    restored=work/"restored"
    products=recover(trial,header,base,meta,delta.unpack(packed["panels.tsv.gz"]),
                     delta.unpack(packed["clocks.tsv.gz"]),restored)
    for stage in PHASES:
        need(verified(restored/stage,meta["pins"][stage],HISTORICAL)==original[stage],
             "acquisition bytes "+stage)
    return packed|products


def check(args,work,trial,header,base):
    contents=verified(args.evidence,args.seal)
    meta=decode(contents.pop("receipts.json"))
    restored=work/"restored"
    products=recover(trial,header,base,meta,delta.unpack(contents.pop("panels.tsv.gz")),
                     delta.unpack(contents.pop("clocks.tsv.gz")),restored)
    need(products==contents,"report drift")
    if args.command=="restore":
        shutil.copytree(restored,args.out)
        for stage in PHASES:
            verified(args.out/stage,meta["pins"][stage],HISTORICAL)
    return args.seal


def main():
    os.umask(0o077)
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,"use -IBS")
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    for command in ("publish","check","restore"):
        p=commands.add_parser(command)
        p.add_argument("source_pin")
        p.add_argument("margin_pin")
        p.add_argument("--margin-source",type=Path,default=src.MARGIN)
        p.add_argument("--margin-evidence",type=Path,default=ROOT.parent/"incidence-margin-01")
        if command=="publish":
            for stage in PHASES:
                p.add_argument(stage,type=Path)
                p.add_argument(stage+"_seal")
            p.add_argument("--failed",nargs=3,action="append",default=[])
        else:
            p.add_argument("evidence",type=Path)
            p.add_argument("seal")
        if command!="check":
            p.add_argument("out",type=Path)
    args=parser.parse_args()
    if args.command!="check":
        roots=[ROOT,args.margin_source,args.margin_evidence]
        roots+=[args.trace,args.time,*[Path(v[1]) for v in args.failed]] if args.command=="publish" else [args.evidence]
        need(not src.physical(args.out).exists() and
             all(not args.out.is_relative_to(src.physical(p)) for p in roots),"fresh separate output")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp).resolve()
        trial,header,base=context(args,work)
        if args.command!="publish":
            return check(args,work,trial,header,base)
        files=publish(args,work,trial,header,base)
        args.out.mkdir(mode=0o700)
        for name,body in files.items():
            write(args.out/name,body)
        seal=manifest(files)
        write(args.out/SEAL,seal)
        verified(args.out,sha(seal))
        return sha(seal)


if __name__=="__main__":
    print(main())
