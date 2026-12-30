"""Frozen pilot, full probes, counterbalanced timing and sealed replay."""
import io
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit as a
import fixture as f
from fixture import need
import model as m
import probe
import report
import runner as r

STAGES={"mini":None, "freeze":"mini","trace":"freeze","time":"trace","axes":"trace"}


def register(stage, kit, binary, source, prior):
    need(source==r.SOURCE, "source")
    need((prior is None)==(stage=="mini"), "prior stage")
    if prior is not None:
        r.pin(prior)
    mini = stage=="mini"
    return dict(stage=stage,kit=r.pin(kit),schema="coarse-pack-1",binary=r.pin(binary),source=source,
                previous=prior,prior_stage=STAGES[stage],image=a.MINI if mini else a.IMAGE,
                truth=a.MINITRUTH if mini else a.TRUTH,plan=None if mini else a.PLAN,
                prior_guard=a.GUARD,cache="prehashed-uncontrolled",jobs=r.jobs(stage))


def pilot():
    image,truth,plan,graph,entries=f.plan()
    need(a.sha(image)==a.MINI and a.sha(truth)==a.MINITRUTH, "fixture pin")
    faults=f.faults(image,entries)
    need(set(faults)==set(r.FAULTS), "fault coverage")
    files={"truth.tsv":truth,"image.coarse":image,
           "geometry.tsv":m.descriptors(io.BytesIO(image),plan)}
    files.update({k+".coarse":raw for k,raw in faults.items()})
    return files, plan, graph


def load_inputs(stage,out,inventory):
    if stage=="mini":
        files,ledger,graph=pilot()
        for name,body in files.items():
            need((out/name).read_bytes()==body,"pilot artifact")
            inventory.add(name)
        return a.Assignment(ledger,files["truth.tsv"],files["geometry.tsv"],graph)
    inventory.update({"truth.tsv","plan.tsv"})
    geo=None
    if stage in ("trace","axes"):
        inventory.add("geometry.tsv")
        geo=(out/"geometry.tsv").read_bytes()
    return a.Assignment((out/"plan.tsv").read_bytes(),(out/"truth.tsv").read_bytes(),geo)


def inspect(out,kit):
    reg=r.obj(out/"registration.json")
    stage=reg["stage"]
    need(r.binary(reg)==r.binary(register(stage,kit,reg["binary"],reg["source"],reg["previous"])),
         "registration drift")
    host=r.obj(out/"host.json")
    need(set(host)=={"os","release","arch","cpus","python","clock"}
         and host["os"] in ("Linux","Darwin") and host["clock"]=="monotonic_ns"
         and type(host["cpus"]) is int and host["cpus"]>0
         and all(type(v) is str and v for k,v in host.items() if k!="cpus"),"host")
    inventory={"registration.json","host.json"}
    assignment=load_inputs(stage,out,inventory)
    tables,resources={},{}
    verified = rejected = last = 0
    for job in reg["jobs"]:
        label,arm,kind,passes,fault=job
        inventory.update(label+"."+suffix for suffix in ("launch","rc","tsv","err"))
        raw=(out/(label+".tsv")).read_bytes()
        rc=r.obj(out/(label+".rc"))
        r.validate(job,(out/(label+".launch")).read_bytes(),rc,last,raw,
                   (out/(label+".err")).read_bytes())
        last=rc["end_ns"]
        resources[label]=rc
        if fault:
            rejected += 1
            continue
        parsed=assignment.parse(raw,arm,kind,passes)
        need(sum(result[0]["pass_ns"] for result in parsed)<=rc["elapsed_ns"],"clock nesting")
        verified+=sum(map(len,parsed))
        if stage=="time":
            tables[label]=parsed
        elif kind=="trace":
            tables[arm]=parsed[0]
    data=dict(stage=stage,registration=a.sha(r.binary(reg)),calls=len(reg["jobs"]),resources=resources,
              verified=verified,rejected=rejected,identity=assignment.key,
              predicates=len(assignment.selected),rows=sum(x[1] for x in assignment.selected))
    losses=b""
    if stage=="time":
        data["results"],losses=report.timing(tables)
    elif stage in ("trace","mini"):
        a.paired(tables,tables if stage=="mini" else None)
        data["results"],losses=report.trace(tables,tables["guard"])
        if stage=="trace":
            inventory.add("sentinels.bin")
            data["sentinels"]=probe.verify((out/"sentinels.bin").read_bytes(),
                                             assignment,tables["anchors"])
    elif stage=="axes":
        inventory.add("stream-control.tsv")
        control=assignment.parse((out/"stream-control.tsv").read_bytes(),"stream","trace",1)[0]
        a.factor_check(control,tables)
        data["results"],losses=report.trace(tables,list(assignment.previous.values()))
    need({p.name for p in out.iterdir()}-{"EVIDENCE.sha256","report.json","losses.tsv"}==inventory,
         "unexpected evidence item")
    return data,losses


def replay(out,kit,seal):
    r.check(out,"EVIDENCE.sha256",seal)
    data,losses=inspect(out,kit)
    need((out/"report.json").read_bytes()==r.binary(data)
         and (out/"losses.tsv").read_bytes()==losses,"nonreproducible report")
    r.check(out,"EVIDENCE.sha256",seal)
    return data


def inherit(prev,kit,pin,stage):
    data=replay(prev,kit,pin)
    need(data["stage"]==STAGES[stage],"incorrect stage")
    reg=r.obj(prev/"registration.json")
    return register(stage,kit,reg["binary"],reg["source"],pin)


def prepare(stage,kit,args,out):
    if stage=="mini":
        exe,mark,source=args
        reg=register(stage,kit,mark,source,None)
        image=out/"image.coarse"
        inputs,_,_=pilot()
        for name,raw in inputs.items():
            r.write(out/name,raw)
    elif stage=="freeze":
        prev,seal,plan,truth=args
        reg=inherit(Path(prev),kit,seal,stage)
        exe=image=None
        for name,path,pin in (("plan.tsv",plan,a.PLAN),("truth.tsv",truth,a.TRUTH)):
            file=r.fixed(Path(path))
            need(r.digest(file)==pin,"untrusted "+name)
            r.write(out/name,file.read_bytes())
    else:
        exe,image,prev,seal=args
        prev=Path(prev)
        reg=inherit(prev,kit,seal,stage)
        for name in ("plan.tsv","truth.tsv"):
            r.write(out/name,(prev/name).read_bytes())
        if stage=="axes":
            r.write(out/"stream-control.tsv",(prev/"stream.tsv").read_bytes())
            r.write(out/"geometry.tsv",(prev/"geometry.tsv").read_bytes())
        r.check(prev,"EVIDENCE.sha256",seal)
    r.write(out/"registration.json",r.binary(reg))
    r.write(out/"host.json",r.binary(r.host()))
    if stage!="mini":
        a.Assignment((out/"plan.tsv").read_bytes(),(out/"truth.tsv").read_bytes())
    return reg,Path(exe) if exe is not None else None,Path(image) if image is not None else None


def collect(stage,kit,args):
    out=Path(args[-1])
    with r.attempt(out):
        reg,exe,image=prepare(stage,kit,args[:-1],out)
        if stage!="freeze":
            with r.immutable(exe,reg["binary"],image,reg["image"]) as unchanged:
                if stage=="trace":
                    roster=a.roster((out/"plan.tsv").read_bytes())[0]
                    sample=bytearray()
                    with image.open("rb") as file:
                        geo=m.descriptors(file,roster,sample)
                    r.write(out/"geometry.tsv",geo)
                    r.write(out/"sentinels.bin",sample)
                if stage=="mini":
                    files,_,_=pilot()
                for job in reg["jobs"]:
                    unchanged()
                    if job[-1] is None:
                        r.capture(out,job,exe,image)
                    else:
                        name=job[-1]+".coarse"
                        with r.immutable(exe,reg["binary"],out/name,a.sha(files[name])) as held:
                            r.capture(out,job,exe,out/name)
                            held()
                    unchanged()
        r.package(kit)
        data,losses=inspect(out,kit)
        r.write(out/"report.json",r.binary(data))
        r.write(out/"losses.tsv",losses)
        r.write(out/"EVIDENCE.sha256",r.listing(out,"EVIDENCE.sha256"))
        seal=r.digest(out/"EVIDENCE.sha256")
        r.check(out,"EVIDENCE.sha256",seal)
        return data,seal


def main():
    os.umask(0o077)
    op,kit,*args=sys.argv[1:]
    r.package(kit)
    if op=="check":
        need(not args,"no arguments")
        files,ledger,graph=pilot()
        data=a.Assignment(ledger,files["truth.tsv"],files["geometry.tsv"],graph)
        return dict(kit=kit,mini=data.key,source=r.SOURCE)
    if op=="replay":
        folder,seal=args
        data=replay(Path(folder),kit,seal)
    else:
        need(op in STAGES,"operation")
        data,seal=collect(op,kit,args)
    return {k:v for k,v in data.items() if k not in ("resources","results")}|{"evidence":seal}


if __name__=="__main__":
    sys.stdout.buffer.write(r.binary(main()))
