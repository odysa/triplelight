"""One immutable seeded file, one child and one output image at a time."""
import argparse
import itertools
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile
import time

import band_model
import disk_panel as disk
import page_check
import panel
from panel import require
import seeded

HERE = Path(__file__).resolve().parent
LAYOUTS = ("auto","grid","online","pages")
KINDS = ("hit","miss","pair","unit","seek")
VERSION = "tl-external-scale-1"
FRAGMENTS = "tl-external-scale-2"
SCHEDULES={VERSION:LAYOUTS, FRAGMENTS:("auto","monge","elastic","dynamic","rolling","online")}


def samples(source,n,seed):
    count = seeded.subjects(n)
    with source.open("rb") as inp:
        for i,slot in enumerate((1,5,10,17)):
            subject = seeded.mix(seed+i) % (count//2) + (i%2)*(count//2)
            row = next(row for row in seeded.group(subject,count,seed) if (row[2]-1)%20 == slot)
            inp.seek(subject*20*24)
            block = list(page_check.TRIPLE.iter_unpack(inp.read(20*24)))
            require(row in block, "sample generator")
            yield [*row,1+(row[2]-1+20)%count]


def levels(leaves):
    nodes = [d for _,d in leaves]
    while True:
        yield nodes
        if len(nodes) == 1:
            return
        above = []
        for i in range(0,len(nodes),64):
            chunk = nodes[i:i+64]
            lower = tuple(map(min,zip(*(d.low for d in chunk))))
            upper = tuple(map(max,zip(*(d.high for d in chunk))))
            above.append(page_check.Descriptor(8+56*len(chunk),lower,upper))
        nodes = above


def forecasts(leaves,trace):
    """Tight directory/leaf cover except for a seek that can stop at its first hit."""
    tree = list(levels(leaves))
    cache = {}
    for rank,order in enumerate(itertools.permutations(range(3))):
        for sample,(s,p,o,absent) in enumerate(trace):
            for kind in KINDS:
                triple = (s,p,absent if kind=="miss" else o)
                nd = 1 if kind=="seek" else 2 if kind=="pair" else 3
                fixed = tuple(sorted((i,triple[i]) for i in order[:nd]))
                lower = (order[1],triple[order[1]]) if kind=="seek" else None
                if (fixed,lower) not in cache:
                    def covers(d):
                        return ((not lower or d.high[lower[0]] >= lower[1]) and
                                all(d.low[i] <= x <= d.high[i] for i,x in fixed))
                    counts,volumes = [],[]
                    for level in tree:
                        hits = level if len(level)==1 else [d for d in level if covers(d)]
                        counts.append(len(hits))
                        volumes.append(sum(d.length for d in hits))
                    cache[fixed,lower] = dict(nodes=counts,images=volumes[0],directory=28+sum(volumes[1:]))
                yield dict(order=rank,sample=sample,kind=kind,**cache[fixed,lower])


def identity(e):
    return tuple(e[k] for k in ("order","sample","kind","rows","hash"))


def check_peek(row,expected,plans,packed):
    for event,oracle,forecast in zip(row["events"],expected,plans,strict=True):
        require(identity(event)==identity(oracle), "prefix answer")
        require(all(event[k] == forecast[k] for k in ("order","sample","kind")), "trace")
        nodes = forecast["nodes"]
        if packed and event["kind"] in ("hit","miss","unit"):
            require(nodes[0] <= 125 and max(nodes[1:],default=0) <= 185, "exact lookup bound")
        actual = [event[k] for k in ("seeks","leaves","directory","images")]
        bound = [sum(nodes)+1,nodes[0],forecast["directory"],forecast["images"]]
        if event["kind"] == "seek":
            require(all(x<=y for x,y in zip(actual,bound,strict=True)), "seek bound")
        else:
            require(actual==bound,"point cover")
        require(event["bytes"]==event["directory"]+event["images"] and event["reads"]>=event["seeks"],
                "meter")
        require(event["ns"]>0 and event["decoded"]>=event["rows"],"query counters")


def config(head,layout):
    mode = layout if layout in ("auto","online",*band_model.MODES) else "fixed"
    return dict(mode=mode,cap=head["cap"],factor=head["factor"] if layout=="grid" else 0,
                data={"raw":head["manifest"]})


def budget(root,reserve,limit):
    if shutil.disk_usage(root).free < reserve:
        raise OSError("global free-space guard")
    size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    if size > limit:
        raise OSError("workspace size guard")
    return size


def archive_facts(builds,head):
    """Cross-arm checks require neither the source nor a retained output image."""
    for old,basic,extended in [("auto","monge","elastic"),("online","rolling","dynamic")]:
        base=builds[old]["events"][0]["parts"]
        for mode in (old,basic,extended):
            build=builds[mode]
            event,=build["events"]
            require(event["framing"]==52*event["parts"]+28*event["windows"]+
                    8*build["audit"]["nodes"]+28,"header lengths")
            require(event["replicas"]==event["scratch_bytes"]==0,"unexpected materialization")
            if mode!=old:
                require(build["audit"]["cuts"]["uniform"]==base,"counterfactual part count")
        require(builds[extended]["audit"]["cuts"]["bound"]<=builds[basic]["audit"]["cuts"]["bound"],
                "widening feasible set raised the optimum")
    require(head["temporary_scope"]=="one child image and trace","workspace identity")


def tight_probes(build,peek,k):
    cuts=build["audit"]["cuts"]
    u,g,c,f=(cuts[name] for name in ("largest","groups","extra","windows"))
    for event,plan in zip(peek["events"],build["prefixes"],strict=True):
        nodes=plan["nodes"]
        if event["kind"] in ("hit","miss","unit"):
            require(nodes[0]<=41 and max(nodes[1:],default=0)<=83,"exact lookup cover")
        elif event["kind"]=="pair":
            pair=(1,2,1,3,2,3)[event["order"]]
            extra={1:4*u,2:2*u+2*g+c,3:10*f}[pair]
            require(nodes[0]<=extra+(event["rows"]+k-1)//k,"pair cover")


def reference(reference_path,head,rows):
    """Require repeatable baseline images, ordered scans and all prefix answers."""
    list(replay(reference_path))
    prior,*observations,_=map(json.loads,reference_path.read_text().splitlines())
    require(prior["format"]==VERSION and head["format"]==FRAGMENTS,"unknown reference")
    require(all(prior[k]==head[k] for k in ("cap","manifest","trace")),"source or packet changed")
    def images(data):
        return {r["layout"]:r["image_sha256"] for r in data
                if r["task"]=="build" and r["layout"] in ("auto","online")}
    require(images(observations)==images(rows),"baseline physical digests changed")
    require(observations[0]["events"]==rows[0]["events"],"raw oracle disagreement")


def run(args):
    root = args.input.resolve(strict=True)
    source,binary = root/"rows.bin",args.binary.resolve(strict=True)
    manifest = json.loads((root/"manifest.json").read_text())
    n,k = manifest["rows"],args.cap
    require(manifest["format"] == seeded.VERSION and source.stat().st_size == 24*n and
            disk.sha(source) == manifest["dump_sha256"] and disk.sha(HERE/"seeded.py") ==
            manifest["generator_sha256"],"seeded input")
    require(not source.stat().st_mode & 0o222,"expected immutable source")
    trace = list(samples(source,n,int(manifest["seed"],0)))
    peak=0
    started=time.monotonic()
    target=root
    version=FRAGMENTS if args.fragments else VERSION
    if args.fragments:
        target=args.workspace.resolve(strict=True)
        require(not target.is_relative_to(root),"keep immutable input outside temporary output")
    def guard():
        nonlocal peak
        if args.max_seconds and time.monotonic()-started>args.max_seconds:
            raise TimeoutError("campaign deadline")
        peak=max(peak,budget(workspace,args.reserve_gib<<30,args.scratch_mib<<20))
    files = [*HERE.rglob("*.rs"), *HERE.glob("*.py"), HERE.parent/"contract.rs",
             HERE.parent/"permutations.rs",HERE.parent/"operations.rs"]
    head = dict(format=version,manifest=manifest,trace=trace,cap=k,factor=args.factor,
                deadline=args.deadline,reserve_gib=args.reserve_gib,scratch_mib=args.scratch_mib,
                binary=disk.sha(binary),boot=panel.boot(),machine=platform.machine(),os=platform.system(),
                kernel=platform.release(),revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=HERE,text=True).strip(),
                compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                code={str(p.relative_to(HERE.parent)):disk.sha(p) for p in sorted(files)})
    if args.fragments:
        head.update(temporary_scope="one child image and trace",max_seconds=args.max_seconds)
        require(not args.ledger.resolve().is_relative_to(root),"keep ledgers outside immutable input")
        if args.reference:
            head.update(reference_sha256=disk.sha(args.reference))
    with args.ledger.open("x") as log, tempfile.TemporaryDirectory(dir=target,prefix="measurement-") as tmp:
        workspace=Path(tmp) if args.fragments else root
        guard()
        def append(obj):
            print(json.dumps(obj,separators=(",",":")),file=log,flush=True)
        append(head)
        trace_path = Path(tmp)/"trace"
        trace_path.write_bytes(b"".join(struct.pack("<4Q",*r) for r in trace))
        def child(path,arm,value,*extra):
            guard()
            out = panel.attempt(binary,path,arm,value,args.deadline,extra,guard)
            guard()
            return out
        row = dict(task="truth",case="raw")
        try:
            row.update(child(source,"truth",n,trace_path))
            require(row["status"]==0,"raw oracle")
            refs = [e for e in row["events"] if "kind" in e]
            hashes = {("raw",e["order"]):e["hash"] for e in row["events"] if "kind" not in e}
            require(len(refs)==len(trace)*30 and len(hashes)==6,"oracle cardinality")
            append(row)
            for layout in SCHEDULES[version]:
                print("building",layout,flush=True)
                cfg = config(head,layout)
                images = {}
                with tempfile.TemporaryDirectory(dir=tmp,prefix=layout+"-") as folder:
                    image,spill = Path(folder)/"image",Path(folder)/"spill"
                    target = f"grid{k}x{args.factor}" if layout=="grid" else f"{layout}{k}"
                    row = dict(task="build",case="raw",layout=layout)
                    row.update(child(source,"stream",target,spill,image))
                    require(row["status"]==0,"build")
                    row.update(length=image.stat().st_size,scratch_length=spill.stat().st_size,
                               image_sha256=disk.sha(image))
                    leaves = []
                    row["audit"] = page_check.validate(source,image,n,k,leaves,cfg["factor"],cfg["mode"])
                    guard()
                    row["predictions"] = {str(k):[disk.predict(leaves,n,k,k,i,cfg["factor"],None,
                                                    row["audit"].get("cuts")) for i in range(6)]}
                    plans = list(forecasts(leaves,trace))
                    row["prefixes"] = plans
                    disk.check(cfg,row,images,hashes)
                    append(row)
                    for rank in range(6):
                        row = dict(task="scan",case="raw",layout=layout,batch=k,order=rank)
                        row.update(child(image,"disk",rank,str(k)))
                        disk.check(cfg,row,images,hashes)
                        append(row)
                    print("probing",layout,flush=True)
                    row = dict(task="peek",case="raw",layout=layout)
                    row.update(child(image,"peek",k,trace_path))
                    require(row["status"]==0,"prefix child")
                    check_peek(row,refs,plans,layout!="pages")
                    require(disk.sha(image)==images["raw"]["image_sha256"],"changed image")
                    append(row)
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {error}"
            append(row)
            raise
        append(dict(peak_named_bytes=peak,binary=disk.sha(binary),boot=panel.boot(),
                    dump_sha256=disk.sha(source),success=True))


def replay(path,reference_path=None):
    head,*rows,tail = map(json.loads,path.read_text().splitlines())
    require(head["format"] in SCHEDULES and tail.get("success") and tail["boot"]==head["boot"] and
            tail["binary"]==head["binary"] and tail["dump_sha256"]==head["manifest"]["dump_sha256"],
            "incomplete or changed run")
    require(tail["peak_named_bytes"] <= head["scratch_mib"]<<20,"peak")
    require(all(row.get("status")==0 and not row["timeout"] and row["rss"]>0 and not row.get("error")
                for row in rows),"process")
    if "reference_sha256" in head:
        require(reference_path is not None,"pass --reference to verify the pinned prior images")
    if reference_path is not None:
        require(head.get("reference_sha256")==disk.sha(reference_path),"reference changed")
        reference(reference_path,head,rows)
    oracle = rows.pop(0)
    refs = [e for e in oracle["events"] if "kind" in e]
    hashes = {("raw",e["order"]):e["hash"] for e in oracle["events"] if "kind" not in e}
    require(len(refs)==len(head["trace"])*30 and len(hashes)==6 and
            len(rows)==8*len(SCHEDULES[head["format"]]),"counts")
    if head["format"]==FRAGMENTS:
        archive_facts({r["layout"]:r for r in rows if r["task"]=="build"},head)
    for layout in SCHEDULES[head["format"]]:
        cfg = config(head,layout)
        images = {}
        group,rows = rows[:8],rows[8:]
        require(all(r["layout"]==layout and r["case"]=="raw" for r in group),"layout")
        require([r["task"] for r in group]==["build"]+["scan"]*6+["peek"] and
                [r["order"] for r in group[1:7]]==list(range(6)),"sequence")
        for r in group[:7]:
            disk.check(cfg,r,images,hashes)
        check_peek(group[-1],refs,group[0]["prefixes"],layout!="pages")
        metadata={}
        if head["format"]==FRAGMENTS:
            event,=group[0]["events"]
            metadata=dict(parts=event["parts"],ops_rows=group[0]["audit"]["cuts"]["ops_rows"],
                          payload=event["payload"],navigation=event["navigation"],framing=event["framing"])
            tight_probes(group[0],group[-1],head["cap"])
        scans = [r["events"][0] for r in group[1:7]]
        yield dict(layout=layout,bytes=group[0]["length"],build_ms=group[0]["events"][0]["build_write_ns"]/1e6,
                   build_rss=group[0]["rss"],max_queue=max(s["peak_pending_rows"] for s in scans),
                   max_rss=max(r["rss"] for r in group[1:7]),reads=scans[0]["file_reads"],
                   scan_ms=[round(s["ns"]/1e6,1) for s in scans],
                   prefix_bytes={key:sum(e["bytes"] for e in group[-1]["events"] if e["kind"]==key)
                                 for key in KINDS},**metadata)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger",type=Path)
    p.add_argument("--input",type=Path)
    p.add_argument("--binary",type=Path)
    p.add_argument("--cap",type=int,default=256)
    p.add_argument("--factor",type=int,default=32)
    p.add_argument("--reserve-gib",type=int,default=15)
    p.add_argument("--scratch-mib",type=int,default=700)
    p.add_argument("--deadline",type=float,default=480)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--fragments",action="store_true")
    p.add_argument("--workspace",type=Path)
    p.add_argument("--max-seconds",type=int,default=0)
    p.add_argument("--reference",type=Path)
    args = p.parse_args()
    if not args.replay:
        if args.fragments and not args.workspace:
            p.error("--fragments requires a separate --workspace")
        if args.reference and not args.fragments:
            p.error("--reference requires --fragments")
        run(args)
    print(json.dumps(list(replay(args.ledger,args.reference)),indent=2))


if __name__ == "__main__":
    main()
