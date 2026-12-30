"""One immutable support census and offline verification without retaining large streams."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
import wire
import pins
from wire import need

ARMS = ("seg","coarse")
NAMES = dict(seg="graph.seg",coarse="image.coarse")
EXAMPLES = ("expected.json","s.bin","o.bin","dual.bin")


def sources(seg,candidate):
    for base,name,kind in ((seg,"SOURCE.sha256","seg"),(seg,"FIXTURE.sha256","fixture"),
                           (candidate,"SOURCE.sha256","coarse")):
        manifest = run.fixed(base)/name
        need(run.digest(manifest)==pins.SOURCES[kind],"untrusted "+kind+" manifest")
        listed = set()
        for line in manifest.read_text(encoding="ascii").splitlines():
            digest,file = line.split("  ",1)
            need(file==Path(file).name and file not in listed and run.digest(base/file)==digest,
                 "unexpected source "+file)
            listed.add(file)
        if kind!="fixture":
            need(listed=={x.name for x in base.glob("*.rs")},"native source set")
    need(run.digest(seg/"expected.json")==pins.EXPECTED,"changed expected outcomes")
    need(run.digest(seg/"reference.json")==pins.SOURCES["historical"],"historical manifest")
    return pins.SOURCES


def fixture(folder):
    raw = (folder/"expected.json").read_bytes()
    need(hashlib.sha256(raw).hexdigest()==pins.EXPECTED,"untrusted fixtures")
    data = json.loads(raw)
    wires = {}
    for mode in wire.MODES:
        name = mode+".bin"
        buf = (folder/name).read_bytes()
        need(hashlib.sha256(buf).hexdigest()==data["sha256"][name],"fixture wire")
        wires[mode] = buf
    facts,sides = wire.tiny_truth(wires)
    need((facts["predicates"],facts["triples"])==(data["predicates"],data["triples"]),
         "fixture cardinality")
    for mode in wire.MODES:
        rows = ["\t".join(map(str,("role",s,*sides[s]))) for s in wire.ROLES[mode]]
        n = len(wires[mode])
        rows.append(f"wire\t{mode}\t{n//wire.WIDTH[mode]}\t{n}")
        need(data["common"][mode]=="\n".join(rows)+"\n","fixture roles")
    return facts,data,wires


def jobs(stage,facts,data,workers):
    for mode in wire.MODES:
        for arm in ARMS:
            digest = data["sha256"][NAMES[arm]] if data else pins.REAL[arm][0]
            yield dict(name=arm+"-"+mode,arm=arm,mode=mode,env=run.ENV,
                       deadline_s=run.DEADLINES[stage],image=digest,binary=workers[arm],reject="",
                       max_bytes=wire.WIDTH[mode]*wire.bounds(mode,facts)[1])
    if data:
        for name,info in sorted(data["faults"].items()):
            arm = info["worker"]
            need(arm in ARMS and name==Path(name).name and info["reason"],"fault registration")
            yield dict(name="reject-"+name,arm=arm,mode=info["mode"],env=run.ENV,
                       deadline_s=run.DEADLINES[stage],image=data["sha256"][name],
                       binary=workers[arm],reject=info["reason"],max_bytes=0)


def registration(kit,stage,workers,prior):
    need(stage in ("mini","real") and (stage=="mini")== (prior is None),"enrollment")
    if prior is not None:
        wire.hash_arg(prior)
    need(set(workers)==set(ARMS) and len({wire.hash_arg(x) for x in workers.values()})==2,
         "two pinned executables")
    return dict(schema="supportstudy1180-v1",stage=stage,kit=kit,sources=pins.SOURCES,
                binaries=workers,prior=prior,inputs=pins.EXPECTED if prior is None else pins.REAL,
                order=list(wire.MODES),prefix_bytes=wire.INTERVAL,deadline_s=run.DEADLINES[stage])


def accept(folder,job,facts,records,wires):
    result = run.read(folder,job,facts)
    if result is None:
        return
    arm,mode = job["arm"],job["mode"]
    if wires:
        need(result["stream"]==wire.fingerprint(wires[mode]),job["name"]+" fixture digest")
    if arm=="coarse":
        wire.paired(records["seg",mode],result)
    records[arm,mode] = result


def inspect(folder,kit):
    reg = run.obj(folder/"registration.json")
    stage,workers = reg["stage"],reg["binaries"]
    need(reg==registration(kit,stage,workers,reg["prior"]),"changed registration")
    host = run.obj(folder/"host.json")
    need(set(host)==set("platform release machine python cpus".split()) and
         host["platform"] in ("darwin","linux"),"host metadata")
    names = {"registration.json","host.json"}
    if stage=="mini":
        facts,data,wires = fixture(folder)
        names.update(EXAMPLES)
    else:
        facts,data,wires = wire.REAL,None,None
    records = {}
    for job in jobs(stage,facts,data,workers):
        names.update(job["name"]+"."+ext for ext in ("launch","receipt","stderr"))
        accept(folder,job,facts,records,wires)
    need({p.name for p in folder.iterdir()}-{"report.json","EVIDENCE.sha256"}==names,
         "different evidence inventory")
    report = wire.reconcile(records,facts)
    if wires:
        wire.tiny_counts(records,wires)
    report.update(stage=stage,binaries=workers,verified=len(records),facts=facts,
                  rejected=len(data["faults"]) if data else 0,
                  profiles=records["coarse","dual"]["accounting"])
    report["worker_transactions"] = {
        job["name"]:{k:v for k,v in run.obj(folder/(job["name"]+".receipt")).items() if k!="stream"}
        for job in jobs(stage,facts,data,workers)}
    return report


def replay(folder,kit,pin):
    run.verify(folder,pin)
    result = inspect(folder,kit)
    need((folder/"report.json").read_bytes()==run.encode(result),"changed report")
    run.verify(folder,pin)
    return result


def collect(args):
    stage,kit,folder = args.verb,args.kit,args.out
    workers = dict(seg=args.seg_sha,coarse=args.coarse_sha)
    programs = dict(seg=args.oracle,coarse=args.candidate)
    reg = registration(kit,stage,workers,args.pin)
    run.write(folder/"registration.json",run.encode(reg))
    run.write(folder/"host.json",run.encode(run.host()))
    locked = [(programs[arm],workers[arm],None) for arm in ARMS]
    if stage=="mini":
        source = run.fixed(args.fixture)
        for name in EXAMPLES:
            path = source/name
            need(0<run.stamp(path)[2]<=8<<20,"tiny fixture extent")
            run.write(folder/name,path.read_bytes())
        facts,data,wires = fixture(folder)
        images = {arm:source/NAMES[arm] for arm in ARMS}
        for name in (*NAMES.values(),*data["faults"]):
            need(name==Path(name).name,"fixture filename")
            path = source/name
            size = run.stamp(path)[2]
            need(0<size<=8<<20,"tiny image extent")
            locked.append((path,data["sha256"][name],size))
    else:
        previous = replay(args.mini,kit,args.pin)
        need(previous["stage"]=="mini" and previous["binaries"]==workers and previous["rejected"],
             "pilot gate")
        images = dict(seg=args.seg,coarse=args.coarse)
        facts,data,wires = wire.REAL,None,None
        locked.extend((images[k],*pins.REAL[k]) for k in ARMS)

    records = {}
    with run.immutable(locked) as check:
        for job in jobs(stage,facts,data,workers):
            name = job["name"]
            image = source/name.removeprefix("reject-") if job["reject"] else images[job["arm"]]
            check()
            print("launch",name,flush=True,file=sys.stderr)
            run.capture(folder,job,programs[job["arm"]],image)
            check()
            accept(folder,job,facts,records,wires)
            print("verified",name,flush=True,file=sys.stderr)
    run.verify(run.HOME,kit,"SHA256SUMS")
    summary = inspect(folder,kit)
    run.write(folder/"report.json",run.encode(summary))
    return summary,run.seal(folder)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(allow_abbrev=False)
    sub = cli.add_subparsers(dest="verb",required=True)
    native = "oracle seg_sha candidate coarse_sha "
    for verb,fields in (("check",""),("sources","seg_src coarse_src"),("mini",native+"fixture out"),
                        ("real",native+"seg coarse mini pin out"),("replay","out pin")):
        p = sub.add_parser(verb,allow_abbrev=False)
        p.add_argument("kit",type=wire.hash_arg)
        for field in fields.split():
            p.add_argument(field,type=wire.hash_arg if field.endswith("_sha") or field=="pin" else Path)
        if verb=="mini":
            p.set_defaults(pin=None)
    args = cli.parse_args()
    run.verify(run.HOME,args.kit,"SHA256SUMS")
    if args.verb=="sources":
        print(run.encode(sources(args.seg_src,args.coarse_src)).decode(),end="")
        return
    if args.verb=="check":
        import checks
        print(run.encode(checks.check()).decode(),end="")
        return
    if args.verb=="replay":
        pin = args.pin
        result = replay(args.out,args.kit,pin)
    else:
        with run.fresh(args.out):
            result,pin = collect(args)
    run.verify(run.HOME,args.kit,"SHA256SUMS")
    summary = {k:v for k,v in result.items() if k not in ("profiles","binaries","worker_transactions")}
    print(run.encode(dict(summary,evidence=pin)).decode(),end="")


if __name__=="__main__":
    main()
