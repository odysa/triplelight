"""Restore the historical source trees from immutable local public siblings."""
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"protocol"))
import identity as i
import proofreader
import spec as s
from strict import MiB,check,direct,index,packed,parse,pin,read,sha

PROTOCOL = "38cfdeb4533ec1a2e327a3151e746a57bdcfacb40039db960a33b7f33deb3ba6"
WRITERS = {
    "01":"9766f3aaa1ee255b3920890f70bce37a52d7a7c750ba286186d28d56a42c6b77",
    "02":"399cd9f8545df8a70ded757543cf5ab0ccfb22a291c39e138a305911d4fd9b0a",
    "03":"d09d161f297b0d307244aacc4c336b35ffbb2996aeaba4afd40529d0308ccde4",
}
BINARY = "463ec3a1bab02e12d6a30b1008446c693cc64058ec87e4e573089dafb4243556"
BUILD = "d7d7696228fb510e6ecc6558e0cac532cd90c48e70a3ca1a4be00a3df1649293"
ATTEMPTS = "e601bff934f167186f0e212c25dcc6ee0853e781c1dff83a0a503cac87e40884"
GUARD = ROOT/"guard"
HISTORY = ROOT/"history"
INTAKE = "bcb14b82aaa07daaf71f97031b96183723411b50a7fb0b7f2f955b69fdf382a0"
COARSE = "02edd852fc744837fe29f6bb48eafa4dad71b28030c8526e4148006543395d88"
PRIOR = "c8ea929aa457039ac1935b7ed382ec0ebd19a76b779e654d74301ad68a2168d1"


def manifest(raw):
    lines = raw.decode("ascii").splitlines()
    items = {}
    for row in lines:
        token,name = row.split("  ")
        check(name not in items and not {"",".",".."}&set(name.split("/")),"manifest path")
        items[name] = pin(token)
    check(items and raw.endswith(b"\n"),"manifest framing")
    return items


def verify_history():
    book = manifest(read(HISTORY/"03.BUILD",BUILD))
    check(book["coarse"]==BINARY,"published treatment executable")
    history = parse(read(HISTORY/"attempts.json",ATTEMPTS))
    check(history.keys()==WRITERS.keys(),"attempt coverage")
    for rev,records in history.items():
        stages = {"compile"} if rev=="01" else {"compile","unit-tests","toybuild","fixture-run","final","lint"}
        check(set(records)=={"checked","flags"}|{k+"."+x for k in stages for x in ("argv","out","err","rc")},
              "attempt command roster")
        for name,row in records.items():
            text = row["body"]
            check(not any(t in text for t in ("/home/","/tmp/","/Users/","/private/")),"private path")  # <redaction-note> Patterns rejected in build logs.
            if name.endswith(".argv"):
                check("<work>/" in text,"symbolic argument")
            else:
                check(sha(text.encode("ascii"))==row["sha256"],"build diagnostic")
            if rev=="03":
                check(book[name]==row["sha256"],"historical build hash")
        for command in stages:
            bad = (rev,command) in {("01","compile"),("02","lint")}
            check(records[command+".rc"]["body"]==("1\n" if bad else "0\n") and
                  bool(records[command+".err"]["body"])==bad,"attempt status")
        if rev!="01":
            toy = parse(records["fixture-run.out"]["body"])
            check((toy["rows"],toy["frames"],toy["rejected"])==(81745,11,17)
                  and "3 passed; 0 failed" in records["unit-tests.out"]["body"],"fixture outcome")
    return proofreader.programs(read(HISTORY/"control.sha256"),s.BIN)


def local_deltas():
    control = manifest(read(GUARD/"original.sha256",s.GUARD))
    for rev,mark in WRITERS.items():
        path = ROOT/"writer/original.sha256" if rev=="03" else HISTORY/(rev+".sha256")
        items = manifest(read(path,mark))
        check(items["src/plan.tsv"]==control["src/plan.tsv"]==i.PLAN,"shared layout plan")
        for name,digest in items.items():
            if control.get(name)==digest:
                if name!="src/plan.tsv":
                    read(GUARD/name,digest)
            elif rev=="01" and name=="src/census/rows.rs":
                read(HISTORY/"01-rows.rs.in",digest)
            else:
                read(ROOT/"writer"/name,digest)
    check(sha(read(GUARD/"build.sh.in")+b"\n")==control["build.sh"],"guard source whitespace")


def own(token):
    check(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode,"require -IBS")
    index(ROOT,"SHA256SUMS",token,MiB)
    index(ROOT/"protocol","SHA256SUMS",PROTOCOL,MiB)
    local_deltas()
    return verify_history()


def public_member(folder,seal,name):
    entries = manifest(read(folder/"SHA256SUMS",seal))
    return read(direct(folder/name),entries[name],4*MiB)


def inputs(results):
    source = direct(results/"incidence-coarse-source-01")
    old = direct(results/"incidence-coarse-01")
    plan = public_member(source,COARSE,"core/plan.tsv")
    pack = public_member(old,PRIOR,"evidence/pack.tsv")
    check(sha(plan)==i.PLAN and sha(pack)==i.PACK,"price inputs")
    return plan,pack


def ledger(results):
    plan,pack = inputs(results)
    raw = i.transcript(i.direct_ledger(plan,pack))
    proofreader.ledger(raw)
    return raw


def writer(rev,parent):
    book = read(ROOT/"writer/original.sha256" if rev=="03" else HISTORY/(rev+".sha256"),WRITERS[rev])
    output = {"SHA256SUMS":book}
    for name,token in manifest(book).items():
        if rev=="01" and name=="src/census/rows.rs":
            data = read(HISTORY/"01-rows.rs.in")
        elif name in parent and sha(parent[name])==token:
            data = parent[name]
        else:
            data = read(ROOT/"writer"/name)
        check(sha(data)==token,"revision "+rev+" "+name)
        output[name] = data
    return output


def sources(results):
    intake = direct(results/"incidence-intake-source-01")
    public_member(intake,INTAKE,"release.py")
    shared = runpy.run_path(str(intake/"release.py"))
    shared["verify"](intake,INTAKE)
    seg = shared["archives"](results)["seg"]
    book = read(GUARD/"original.sha256",s.GUARD)
    guard = {"SHA256SUMS":book}
    plan,pack = inputs(results)
    prior = direct(results/"incidence-coarse-01/evidence")
    policy = results/"incidence-coarse-source-01/core/plan.tsv"
    check(i.approved(prior,policy)==s.AUTH,"prior full-order controls")
    for name,token in manifest(book).items():
        if name=="src/plan.tsv":
            data = plan
        elif name.startswith("prior/"):
            data = read(prior/name[6:])
        elif name.startswith("driver/") and name[7:] in {
                "contract.py","launch.py","pins.json","reference.BUILD","reference.json"}:
            data = seg[name[7:]]
        elif name=="build.sh":
            data = read(GUARD/"build.sh.in")+b"\n"
        else:
            data = read(GUARD/name)
        check(sha(data)==token,"guard "+name)
        guard[name] = data
    check(guard["prior/pack.tsv"]==pack,"shared price inputs")
    return {"control":guard,**{"revision-"+k:writer(k,guard) for k in WRITERS}}


def restore(results,fresh):
    archives = sources(results)
    target = direct(fresh,True)
    check(not target.is_relative_to(results) and not target.is_relative_to(ROOT),"separate output")
    target.mkdir(mode=0o700)
    pins = {"control":s.GUARD,**{"revision-"+k:v for k,v in WRITERS.items()}}
    for group,items in archives.items():
        for name,body in items.items():
            out = target/group/name
            out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with out.open("xb") as stream:
                stream.write(body)
        index(target/group,"SHA256SUMS",pins[group],4*MiB)
    index(target/"control/driver","SHA256SUMS",s.DRIVER,MiB)
    check(i.known(target/"control/driver")==s.KNOWN,"guard projection")
    print("restored",packed(pins).decode().strip())
