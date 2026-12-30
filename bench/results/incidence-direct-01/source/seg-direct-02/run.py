"""Freeze once, then build the pinned HDT directly into one stock full SEG image."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import signal
import sys
from time import monotonic_ns, time_ns

sys.path.insert(0,str(Path(__file__).resolve().parent))
import contract as c
from contract import HERE,digest,encode,need,parse,pinned,size,small
import meter as m


def sha(file):
    with file.open("rb") as src:
        return hashlib.file_digest(src,"sha256").hexdigest()


def artifact(file):
    s=file.stat()
    return {"bytes":size(file),"sha256":sha(file),"allocated":s.st_blocks*512}


def identity(p):
    s=p.stat()
    return [s.st_dev,s.st_ino,size(p),s.st_mtime_ns,s.st_ctime_ns]


def software():
    raw=small(HERE/"SHA256SUMS")
    names=set()
    for line in raw.decode().splitlines():
        pin,name=line.split("  ",1)
        need(name==Path(name).name and name not in names,"manifest format")
        pinned(HERE/name,pin)
        names.add(name)
    need({"run.py","meter.py","contract.py","launch.py","pins.json","reference.stderr","reference.json"}<=names,"missing software pin")
    pinned(HERE/"launch.py",c.LAUNCH)
    pinned(HERE/"reference.json",c.CODES_RECEIPT)
    pinned(HERE/"reference.stderr",c.MAP_LOG)
    return digest(raw)


def metadata(paths):
    D={k:Path(p) for k,p in paths.items()}
    need(all(p==p.resolve(strict=True) for p in D.values()),"staging path changed")
    need("proof" not in D or 0<size(D["proof"])<16<<20,"unexpected build proof length")
    need(size(D["hdt"])==c.source["hdt_bytes"],"HDT length")
    binaries={}
    for key in ("importer","feeder","rect","python"):
        p=D[key]
        need(os.access(p,os.X_OK) and 1000<size(p)<256<<20,"executable "+str(p))
        with p.open("rb") as fp:
            need(fp.read(4)==b"\x7fELF","Linux ELF required for "+key)
        binaries[key]=sha(p)
    pinned(D["patch"],c.PATCH)
    need(Path(sys.executable).resolve()==D["python"],"runtime changed")
    return dict(software=software(),kit=str(HERE),paths=paths,programs=binaries,patch=c.PATCH,
                build_proof=sha(D["proof"]) if "proof" in D else None,
                hdt=identity(D["hdt"]),hdt_pin=c.source["hdt_sha256"],python=sys.version,
                boot=digest(Path("/proc/sys/kernel/random/boot_id").read_bytes()),
                kernel=os.uname().release,arch=os.uname().machine)


def parent(root):
    d=root.parent
    need(d.is_dir() and d.resolve()==d and os.getuid()==d.stat().st_uid and
         d.stat().st_mode&0o077==0,"use existing private parent mode 0700")
    need(not os.path.lexists(root),"fresh output required")
    return d


def freeze(args):
    paths={k:str(getattr(args,k).resolve(strict=True)) for k in ("importer","feeder","rect","hdt","patch")}
    paths["python"]=str(Path(sys.executable).resolve())
    if args.proof:
        paths["proof"]=str(args.proof.resolve(strict=True))
    data=metadata(paths)
    c.verify_fixed(data["programs"],dict(importer=args.importer_sha,feeder=args.feeder_sha,
                                        rect=args.rect_sha),"binary pin")
    need(args.boot_sha==data["boot"],"boot changed")
    out=args.output.absolute()
    d=parent(out)
    need(m.free(d)>=c.START_FREE,"insufficient post-staging disk")
    need(60<=args.timeout<=86400,"invalid global deadline")
    plan=dict(version=c.VERSION,output=str(out),timeout=args.timeout,metadata=data,
              frozen_utc_ns=time_ns(),available=m.free(d),source_revision=c.pins["stock_revision"],
              expected=c.whole,physical=c.PAYLOAD,start_free=c.START_FREE,guard=c.FLOOR,
              dictionary_kit=c.CODEMAP,feed_kit=c.HDT_FEED)
    m.save(args.plan,plan)
    print(sha(args.plan),flush=True)


def machine(root):
    device=root.stat().st_dev
    dev=f"{os.major(device)}:{os.minor(device)}"
    fields={key:int(rest.split()[0])*1024 for key,rest in
            (line.split(":",1) for line in Path("/proc/meminfo").read_text().splitlines())
            if key in {"MemAvailable","MemTotal"}}
    sysdev=Path("/sys/dev/block",dev).resolve()
    rotation="unknown"
    for path in (sysdev,sysdev.parent):
        try:
            rotation=(path/"queue/rotational").read_text().strip()
            break
        except OSError:
            pass
    fs=sorted({l.split(" - ",1)[1].split()[0] for l in Path("/proc/self/mountinfo").read_text().splitlines()
               if l.split()[2]==dev})
    return dict(device=dev,rotational_hint=rotation,filesystem=fs,memory=fields,
                free=m.free(root),cpu_affinity=sorted(os.sched_getaffinity(0)),load=list(os.getloadavg()))


def commands(plan,kit=HERE):
    d=plan["metadata"]["paths"]
    cmd=[d["rect"],*c.LIMITS]
    sink=[d["python"],"-IBS","-Werror",str(kit/"run.py"),"sink"]
    return {
       "map":[["dictionary",[d["importer"],"--wdbench-codemap",d["hdt"],"map"]]],
       "build":[["producer",[d["python"],"-IBS","-Werror",str(kit/"launch.py"),
                              d["feeder"],d["hdt"],"map","--mib","6144","--prefix-bits","9"]],
                ["writer",cmd+["build",str(c.N),"image.seg",str(c.SEG)]]],
       "inspect":[["check",cmd+["check","image.seg"]]],
       **{o:[["read-"+o,cmd+["read","image.seg",o]],["hash-"+o,sink]]
          for o in ("PSO","POS")}
    }


def sync(directory):
    fd=os.open(directory,os.O_DIRECTORY|os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sink():
    buf=bytearray(1<<20)
    view=memoryview(buf)
    h=hashlib.sha256()
    n=0
    while length:=sys.stdin.buffer.readinto(buf):
        h.update(view[:length])
        n+=length
    sys.stdout.buffer.write(encode(dict(bytes=n,sha256=h.hexdigest())))


def inventory(p):
    return {x.name for x in p.iterdir()}


def check_outputs(root,stage):
    data=root/"work"
    if stage=="map":
        need(inventory(data/"map")=={"codes.json","dictionary.unified","codes.u64le"},"map outputs")
        need(size(data/"map/dictionary.unified")==c.DICT and size(data/"map/codes.u64le")==c.CODES,
             "map lengths")
        c.dictionary_log(small(root/"dictionary.stdout",0),small(root/"dictionary.stderr",128))
        receipt=small(data/"map/codes.json",65536)
        c.dictionary(receipt)
        with (root/"codes.json").open("xb") as fp:
            fp.write(receipt)
    elif stage=="build":
        need(inventory(data)=={"map","image.seg","tmp"} and not inventory(data/"tmp"),"nonempty staging")
        need(not small(root/"writer.stdout") and size(data/"image.seg")==c.SEG,"SEG length")
        c.numeric(small(root/"producer.stderr",4096),small(root/"codes.json"))
        c.image(small(root/"writer.stderr"),"build")
    elif stage=="inspect":
        c.image(small(root/"check.stderr"),"check")
        receipt=c.dictionary(small(root/"codes.json"))
        ids=c.predicate_ids(data/"map/codes.u64le",receipt)
        c.parts(small(root/"check.stdout",4<<20),ids)
        m.save(root/"predicates.json",ids)
    else:
        c.image(small(root/f"read-{stage}.stderr"),"read",stage)
        need(not small(root/f"hash-{stage}.stderr"),"sink diagnostics")
        c.stream(small(root/f"hash-{stage}.stdout"),stage)


def measure(root,plan,group,result):
    data=root/"work"
    data.mkdir(mode=0o700)
    (data/"tmp").mkdir(mode=0o700)
    # The stock writer publishes by hard link in this exact filesystem.
    tmp=data/"tmp"
    (tmp/"test").touch(exist_ok=False)
    os.link(tmp/"test",tmp/"link")
    (tmp/"link").unlink()
    (tmp/"test").unlink()
    sync(root)
    sync(root.parent)
    need(m.free(root)>=c.START_FREE,"post-staging floor")
    deadline=monotonic_ns()+plan["timeout"]*10**9
    for name,jobs in commands(plan).items():
        result["stage"]=name
        timing=m.phase(root,name,jobs,group,deadline)
        if name=="build":
            sync(data)
            dur=monotonic_ns()
            m.save(root/"published.json",dict(writer_reaped=timing["end"],synced=dur))
        check_outputs(root,name)
    result["stage"]="postflight"
    need(small(root/"codes.json")==small(data/"map/codes.json"),"changed receipt")
    receipt=c.dictionary(small(root/"codes.json"))
    artifacts={}
    for path,pin in (("map/dictionary.unified",c.source["dictionary_sha256"]),
                     ("map/codes.u64le",receipt["codes_sha256"]),
                     ("image.seg",c.whole["stock_seg_sha256"])):
        need(monotonic_ns()<deadline,"deadline")
        item=artifact(data/path)
        need(item["sha256"]==pin and (data/path).stat().st_nlink==1,"physical hash or alias "+path)
        artifacts[path]=item
    m.save(root/"artifacts.json",artifacts)
    need(metadata(plan["metadata"]["paths"])==plan["metadata"],"input or software identity changed")
    need(monotonic_ns()<deadline and m.free(root)>=c.FLOOR,"end condition")


def acquire(args):
    raw=pinned(args.plan,args.sha)
    plan=parse(raw)
    c.verify_fixed(plan,dict(version=c.VERSION,guard=c.FLOOR,physical=c.PAYLOAD,
                   start_free=c.START_FREE,expected=c.whole,source_revision=c.pins["stock_revision"],
                   dictionary_kit=c.CODEMAP,feed_kit=c.HDT_FEED),"protocol")
    need(type(plan["timeout"]) is int and 60<=plan["timeout"]<=86400,"invalid deadline")
    root=Path(plan["output"])
    parent(root)
    root.mkdir(mode=0o700)
    result=dict(plan=args.sha,stage="admit",status="failed",begin_utc_ns=time_ns())
    def interrupt(sig,frame):
        raise InterruptedError(f"signal {sig}")
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(sig,interrupt)
    try:
        m.save(root/"plan.json",plan)
        need(sha(root/"plan.json")==args.sha,"noncanonical plan")
        need(metadata(plan["metadata"]["paths"])==plan["metadata"],"provenance changed")
        group=m.cgroot()
        need((group/"cgroup.procs").read_text().split()==[str(os.getpid())],"dedicated service required")
        result.update(before=machine(root),cgroup=m.cgroup(group),
                      service=digest(str(group).encode()))
        m.clean(result["cgroup"])
        need(result["before"]["free"]>=c.START_FREE,"minimum initial free space")
        need(not {"tmpfs","ramfs"}&set(result["before"]["filesystem"]),"disk filesystem required")
        with Path(plan["metadata"]["paths"]["hdt"]).open("rb") as file:
            fcntl.flock(file,fcntl.LOCK_SH|fcntl.LOCK_NB)
            measure(root,plan,group,result)
        result.update(after=machine(root),end_group=m.cgroup(group))
        m.clean(result["end_group"])
        need((group/"cgroup.procs").read_text().split()==[str(os.getpid())],"unexpected residual process")
        result.update(status="complete",stage="done")
    except BaseException as exc:
        result["error"]=repr(exc)
        raise
    finally:
        result["end_utc_ns"]=time_ns()
        result["files"]={f.name:sha(f) for f in sorted(root.iterdir()) if f.is_file()}
        m.save(root/"final.json",result)
        sync(root)
        print(result["status"],sha(root/"final.json"),flush=True)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("sink")
    f=sub.add_parser("freeze")
    a=sub.add_parser("run")
    for k in ("importer","feeder","hdt","rect","patch","output","plan"):
        f.add_argument("--"+k,type=Path,required=True)
    for k in ("importer-sha","feeder-sha","boot-sha"):
        f.add_argument("--"+k,required=True)
    f.add_argument("--proof",type=Path)
    f.add_argument("--rect-sha",default=c.RECT)
    f.add_argument("--timeout",type=int,default=21600)
    a.add_argument("--plan",type=Path,required=True)
    a.add_argument("--sha",required=True)
    args=p.parse_args()
    if args.action=="sink":
        sink()
        return
    need(sys.platform=="linux" and sys.version_info>=(3,11),"Linux Python 3.11+ required")
    freeze(args) if args.action=="freeze" else acquire(args)


if __name__=="__main__":
    main()
