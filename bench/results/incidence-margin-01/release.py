"""Read only sealed metadata and ordinal tables. Never launch a graph worker."""
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))

from common import (CLOCKS, EXEC, EXE_SOURCE, FIELDS, HIST, HOME, K, MANIFEST, SEAL,
                    authenticated, canonical, digest, encode, line, manifest, need,
                    pack, path, read, rows, schedule, unpack, valid, write)
import replay
import report

SOURCE = HOME.parent/"incidence-margin-source-01"
SOURCE_PIN = "489a8931d42adaee22d3b00502078e517948a4aba006cc7a0fa52c83da6a1e87"
PINS = {"marginreal1264/hist/SHA256SUMS":HIST,"marginreal1264/exec/SHA256SUMS":EXEC,
        "marginreal1264/exec/SOURCE.sha256":EXE_SOURCE,
        "margin1261/plan.py":"fc28e02da311b682576d87c294d7993cd1714e375ee9f3c2ca75530ffec2e97d",
        "margin1261/solve.py":"e566c01a0f4c05a9d62e10449c89e5887acb431cc3ff7f9d5e6ad6aa508d61c2",
        "marginaudit1262/SHA256SUMS":"bc1a3c902759f07765479389b943cccff161e624dc50ded144cbf90cc1827932"}
TEMPLATES = "common.py geometry.py replay.py report.py release.py tests.py METHODS.md".split()
STAGES = ("hist","plan","trace","time")
INPUTS = ["hist.tsv","control.tsv",*("trace-"+a+".tsv" for k,a in schedule("trace")),
          *("time-"+k+".tsv" for k,a in schedule("time"))]


def source(pathname,mark):
    folder = path(Path(pathname))
    listing = read(folder/MANIFEST)
    need(digest(listing)==valid(mark)==SOURCE_PIN,"sibling release")
    seen = set()
    for item in listing.decode("ascii").splitlines():
        expected,key = item.split("  ")
        file = folder/key
        need(file.resolve()==file and file.is_relative_to(folder) and key not in seen,"source path")
        seen.add(key)
        need(digest(read(file))==valid(expected) and PINS.get(key,expected)==expected,"source member "+key)
    need(seen>=PINS.keys(),"registered source roots")
    return folder


def code(folder,pin):
    files = {key:read(folder/key) for key in TEMPLATES}
    need(digest(manifest(files))==valid(pin),"extractor identity")
    return files


def receipts(members,stage):
    pre = canonical(members["admission.json"])
    post = canonical(members["rehash.json"])
    need(pre["files"]==post["files"],"admission drift")
    jobs = ["worker"] if stage=="hist" else [key for key,arm in schedule(stage)]
    return dict(files=pre["files"],admission_ns=pre["ns"],rehash_ns=post["ns"],
                processes={key:canonical(members[key+".rc"]) for key in jobs})


FAILURES = {"ValueError","TimeoutError","OSError","PermissionError","RuntimeError","FileNotFoundError",
            "AssertionError","MemoryError","KeyboardInterrupt","FileExistsError","TypeError","KeyError","other"}


def validate_refusal(item):
    stage = item["stage"]
    need(set(item)=={"stage","seal","error","manifest"} and stage in ("hist","trace","time")
         and item["error"] in FAILURES,"failure receipt")
    allowed = {"failure.json","admission.json","rehash.json","report.json","registration.json","control.tsv"}
    if stage=="hist":
        allowed.update(("hist.tsv","moments.tsv","worker.rc"))
    else:
        allowed.update(("hist.sha256","hist.json","policy.tsv","costs.tsv","summary.json"))
        allowed.update(key+suffix for key,arm in schedule(stage) for suffix in (".rc",".err",".tsv"))
    listing = item["manifest"]
    need(digest(listing.encode("ascii"))==valid(item["seal"]),"failed attempt pin")
    names = []
    for line in listing.splitlines(keepends=True):
        mark,name = line.split("  ")
        need(name.endswith("\n") and valid(mark) and name[:-1] in allowed,"failed attempt member")
        names.append(name[:-1])
    need(names==sorted(set(names)) and "failure.json" in names,"failure enrollment")


def refusal(stage,directory,seal):
    need(stage in ("hist","trace","time"),"refusal stage")
    files = authenticated(Path(directory),seal,"INCOMPLETE.sha256")
    error = canonical(files["failure.json"])["error"]
    return dict(stage=stage,seal=seal,error=error if error in FAILURES else "other",
                manifest=manifest(files).decode("ascii"))


def capture(locations,pins):
    raw = {}
    for stage in STAGES:
        directory = path(locations[stage])
        if stage=="plan":
            raw[stage] = {k:read(directory/k) for k in ("summary.json","policy.tsv","costs.tsv")}
            need(digest(raw[stage]["summary.json"])==valid(pins[stage]),"planner pin")
        else:
            raw[stage] = authenticated(directory,pins[stage],SEAL)
            raw[stage][SEAL] = manifest(raw[stage])
    inputs = {k:raw["hist"][k] for k in ("hist.tsv","control.tsv")}
    for key,arm in schedule("trace"):
        inputs["trace-"+arm+".tsv"] = raw["trace"][key+".tsv"]
    for key,arm in schedule("time"):
        data = rows(raw["time"][key+".tsv"],FIELDS,K)
        inputs["time-"+key+".tsv"] = line(["frame",*CLOCKS])+b"".join(
            line([v[0],*v[-5:]]) for v in data)
    meta = {k:receipts(raw[k],k) for k in ("hist","trace","time")}
    return raw,inputs,meta


def derive(meta,inputs):
    seen = set()
    for refusal in meta["rejections"]:
        key = refusal["seal"]
        need(key not in seen,"duplicate failure")
        validate_refusal(refusal)
        seen.add(key)
    files,reports,entries,trace,clocks = replay.restore(meta,inputs)
    products = report.render(meta,reports,entries,trace,clocks)
    return files,products


def publish(hp,src,sp,*args):
    need(len(args)>=9 and (len(args)-9)%4==0,"expect four pairs, destination and optional refusals")
    locations = dict(zip(STAGES,map(Path,args[:8:2]),strict=True))
    pins = dict(zip(STAGES,args[1:8:2],strict=True))
    out = path(Path(args[8]))
    extras = args[9:]
    need(all(not out.is_relative_to(d) for d in [HOME,Path(src),*locations.values()]),"separate output")
    out.mkdir(mode=0o700)
    try:
        templates = code(HOME,hp)
        source(src,sp)
        failed = []
        for flag,stage,directory,mark in zip(*(iter(extras),)*4,strict=True):
            need(flag=="--failed","unknown option")
            failed.append(refusal(stage,directory,mark))
        raw,inputs,meta = capture(locations,pins)
        meta.update(stages=pins,source=sp,extractor=hp,rejections=failed)
        restored,products = derive(meta,inputs)
        for key in STAGES:
            need(raw[key]==restored[key],"nonidentical raw stage "+key)
        for key,value in (templates|inputs|products|{"receipts.json":encode(meta)}).items():
            if key.endswith(".tsv"):
                compressed = pack(value)
                need(unpack(compressed)==value,"table round trip")
                write(out/(key+".gz"),compressed)
            else:
                write(out/key,value)
        seal = manifest({f.name:read(f) for f in out.iterdir()})
        write(out/MANIFEST,seal)
        return digest(seal)
    except BaseException as failure:
        write(out/"failure.json",encode(dict(error=type(failure).__name__)))
        write(out/"INCOMPLETE.sha256",manifest({f.name:read(f) for f in out.iterdir()}))
        raise


def inspect(pin,src=SOURCE):
    content = authenticated(HOME,pin)
    meta = canonical(content["receipts.json"])
    code(HOME,meta["extractor"])
    source(src,meta["source"])
    inputs = {k:unpack(content[k+".gz"]) for k in INPUTS}
    restored,products = derive(meta,inputs)
    names = {*TEMPLATES,"receipts.json",*(k+".gz" for k in INPUTS)}
    for key,value in products.items():
        tsv = key.endswith(".tsv")
        member = key+".gz" if tsv else key
        actual = unpack(content[member]) if tsv else content[member]
        need(actual==value,"derived table "+key)
        names.add(member)
    need(names==set(content),"unexpected release member")
    return restored


def restore(pin,folder,src=SOURCE):
    destination = path(Path(folder))
    need(not destination.is_relative_to(HOME) and not destination.is_relative_to(Path(src)),
         "separate restore root")
    files = inspect(pin,src)
    destination.mkdir(mode=0o700)
    for stage,contents in files.items():
        root = destination/stage
        root.mkdir(mode=0o700)
        for name,data in contents.items():
            write(root/name,data)
            need(read(root/name)==data,"restore readback")


if __name__=="__main__":
    os.umask(0o077)
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,"use -IBS")
    command,*params = sys.argv[1:]
    if command=="publish":
        print(publish(*params))
    elif command=="check":
        inspect(*params)
        print(params[0])
    elif command=="restore":
        restore(*params)
        print(params[0])
    else:
        raise SystemExit("expected publish, check or restore")
