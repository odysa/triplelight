"""Build, verify and scan an append-only adaptive index in fresh processes."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import tempfile

import band_model
import overlap_model
import page_check
import seeded
import panel
import stream_panel
import grid_model
import natural_check
import route_check
from panel import require

HERE = Path(__file__).resolve().parent
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")
VERSION = "tl-adaptive-disk-1"
GRID = "tl-adaptive-disk-2"
VARIABLE = "tl-adaptive-disk-3"
CUBE = 96
SHAPES = {"cube": (CUBE,CUBE), "thin": (640,2)}


def sha(path):
    with path.open("rb") as file:
        digest = hashlib.sha256()
        for data in iter(lambda: file.read(1 << 20), b""):
            digest.update(data)
        return digest.hexdigest()


def ceiling(n, d):
    return (n + d - 1) // d


def dimensions(n, cap, batch):
    require(n >= 1 and 0 < cap < 1 << 32 and batch > 0, "dimensions")
    windows = count = ceiling(n, cap)
    nodes, directory = 0, 28
    while count > 1:
        directory += 56 * count
        count = ceiling(count, 64)
        directory += 8 * count
        nodes += count
    staged = (windows-1)*min(batch, cap) + min(batch, n-(windows-1)*cap)
    return dict(rows=n, cap=cap, batch=batch, source_bytes=24*n, windows=windows, nodes=nodes,
                directory_bytes=directory, pending_limit=staged, pending_bytes=24*staged,
                max_window_loads=ceiling(min(cap, n), batch))


def overlap(leaves, field):
    spans = sorted((e.low[field], e.high[field], i) for i, (_,e) in enumerate(leaves))
    active = set()
    previous = -1
    for j, (lo, hi, i) in enumerate(spans):
        if previous >= lo or (j + 1 < len(spans) and spans[j+1][0] <= hi):
            active.add(i)
        previous = max(previous, hi)
    return active


def predict(leaves, n, cap, batch, order, factor=0, solid=None, cuts=None):
    shape = dimensions(n, cap, batch)
    require(len(leaves) == shape["windows"], "window coverage")
    merge = bool(order or factor or cuts)
    active = overlap(leaves, order//2) if merge else set()
    maximum = risk = minimum = shape["directory_bytes"]
    calls = shape["nodes"] + 1
    for i, (rows, descriptor) in enumerate(leaves):
        k = ceiling(rows, batch) if merge and len(leaves) > 1 else 1
        minimum += descriptor.length
        maximum += k * descriptor.length
        risk += (k if i in active else 1) * descriptor.length
        calls += k if i in active else 1
    stats = dict(minimum=minimum, maximum=maximum, interval_upper=risk, seek_upper=calls,
                 overlapping=len(active))
    if factor or cuts:
        stats.update(grid_model.adaptive_limits(n,cap,batch,order,cuts) if cuts else
                     grid_model.bounds(n,cap,factor,batch,order))
        stats.update(grid_model.fences(leaves,batch,order))
        if solid and batch >= cap:
            q,t = solid
            stats["rank_peak"] = grid_model.cube_rank(leaves,q,order,t)
    return stats


def expected(header):
    for case in header["data"]:
        yield dict(case=case, task="build")
        if header["data"][case]["oracle"]:
            yield dict(case=case, task="truth")
        sequence = [(i,b) for b in header["batches"] for i in range(6)]
        for pair in range(header["pairs"]):
            for reverse in (False,True):
                for order,batch in sequence[::-1 if reverse else 1]:
                    yield dict(case=case, task="scan", order=order, batch=batch, pair=pair, reverse=reverse)


def check(header, record, images, hashes):
    case, task = record["case"], record["task"]
    require(record.get("status") == 0 and not record.get("timeout") and not record.get("error"), "child")
    require(record["rss"] > 0 and record["user_s"] >= 0 and record["sys_s"] >= 0, "resources")
    n, cap = header["data"][case]["rows"], header["cap"]
    factor = header.get("factor",0)
    mode = header.get("mode","fixed")
    variable = mode != "fixed"
    if task == "truth":
        require(len(record["events"]) == 6, "oracle")
        for i,e in enumerate(record["events"]):
            require(e["rows"] == n and e["order"] == i, "oracle shape")
            hashes[case,i] = e["hash"]
        return
    e, = record["events"]
    require(e["rows"] == n, "row count")
    if task == "build":
        magic = "TLGRID01" if factor or variable else "TLPAGE01"
        require(e["magic"] == magic and e["checked"] == n and e["limit"] == cap
                and e.get("factor",0) == factor and e.get("mode","fixed") == mode, "build")
        require(e["scratch_bytes"] == record["scratch_length"] == 0, "unexpected spill")
        require(e["image_bytes"] == record["length"] == sum(e[k] for k in
                ("payload","navigation","replicas","framing")), "image")
        layout = dimensions(n,cap,1)
        require(e["windows"] == layout["windows"] and e["directory_bytes"] == layout["directory_bytes"],
                "layout")
        audit = dict(record["audit"])
        if variable:
            cuts = audit.pop("cuts")
            require(0 <= cuts["fallback"] <= cuts["windows"] and 0 <= cuts["ops_rows"] <= n,
                    "sorting budget")
            if mode in (*band_model.MODES,*overlap_model.MODES):
                require(e["parts"]==cuts["parts"]<=cuts["bound"]<=cuts["uniform_bound"] and
                        cuts["uniform"]<=cuts["uniform_bound"] and cuts["chosen"]<=cuts["groups"] and
                        0<=cuts["regressed"]<=cuts["changed"]<=cuts["fallback"],"fragment counts")
            if mode in overlap_model.MODES:
                require(0<=cuts["unordered"]<=cuts["direct"]<=cuts["chosen"] and
                        cuts["ops_rows"]+cuts["unordered_rows"]<=n,"overlap budget")
            if mode in band_model.ELASTIC:
                require(0<=cuts["mixed_long"]<=cuts["long_bands"]<=cuts["chosen"] and
                        cuts["long_bands"]<=cuts["extended"]<=layout["windows"],"ordered bands")
            estimate = grid_model.adaptive_dimensions(n,cap,cap,mode)
            require(cuts["epochs"] == estimate["epochs"] and cuts["largest"] <= estimate["largest"]
                    and cuts["groups"] <= estimate["groups"], "cut budget")
        require(audit == {k:layout[k] for k in ("nodes","windows","rows")}, "tree audit")
        if (factor or variable) and case in SHAPES and cap > 1 and n % cap == 0:
            q,t = SHAPES[case]
            lower = (grid_model.cube_bound(q,cap) if t == q else
                     grid_model.weighted_bound(q,t,cap,grid_model.isqrt(cap)))
            for b,plans in record["predictions"].items():
                if int(b) >= cap:
                    require(max(p["rank_peak"] for p in plans) >= lower,"weighted cuts")
        images[case] = record
        return
    order, batch = record["order"], record["batch"]
    shape = dimensions(n,cap,batch)
    image = images[case]
    forecast = image["predictions"][str(batch)][order]
    require((e["order"],e["batch"]) == (order,batch), "scan identity")
    require(e["hash"] == hashes.setdefault((case,order),e["hash"]), "ordered digest")
    require(e["file_bytes"] == image["length"] == forecast["minimum"], "file size")
    require(e["directory_calls"] == shape["nodes"] + 1 and
            e["directory_bytes"] == shape["directory_bytes"], "directory access")
    require(e["window_reads"] - e["reopened"] == shape["windows"], "window access")
    require(e["file_reads"] >= e["file_seeks"] == e["directory_calls"] + e["window_reads"], "calls")
    require(e["file_read_bytes"] == e["window_bytes"]+e["directory_bytes"] ==
            e["file_bytes"]+e["repeat_bytes"], "read bytes")
    require(e["upper_bytes"] == forecast["maximum"] >= forecast["interval_upper"]
            >= e["file_read_bytes"], "read budget")
    require(e["file_seeks"] <= forecast["seek_upper"], "seek budget")
    require(e["direct"]+e["staged"] == n <= e["decoded"], "scan coverage")
    require(e["peak_heads"] <= shape["windows"] and e["peak_pending_rows"] <= shape["pending_limit"],
            "merge frontier")
    require(e["pushes"] <= e["sorted"] and e["staged"] <= e["buffered"], "merge accounting")
    require(0 < e["ranges"] <= 3*e["window_reads"] and e["ns"] > 0, "local enumerations")
    if factor or variable:
        limits = (grid_model.adaptive_limits(n,cap,batch,order,image["audit"]["cuts"]) if variable else
                  grid_model.bounds(n,cap,factor,batch,order))
        if variable:
            planned = grid_model.adaptive_dimensions(n,cap,batch,mode)
            require(24*limits["pending_bound"] <= planned["live_bytes"], "pre-build bound")
        require(all(forecast[key] == value for key,value in limits.items()), "grid forecast")
        require(forecast["fence_active"] <= limits["active_bound"] and
                e["peak_heads"] <= limits["head_bound"], "active strips")
        require(e["peak_pending_rows"] <= forecast["fence_pending"] <= limits["pending_bound"],
                "queued triples")
        if batch >= cap:
            require(e["file_read_bytes"] == e["file_bytes"] and e["reopened"] == 0, "single pass")
            if case in SHAPES:
                require(forecast["rank_peak"] - cap - 1 <= e["peak_pending_rows"] <= forecast["rank_peak"],
                        "cube rank forecast")


def inputs(args, tmp):
    paths, descriptions = {}, {}
    for name in args.cases:
        if name in ("cycle","switch","shuffle","parallel","sweep"):
            import position_check
            path=tmp/(name+".bin")
            info=position_check.fixture(path,name)
        elif name in natural_check.RUNS or name in route_check.PATTERNS:
            path=tmp/(name+".bin")
            with path.open("xb") as out:
                (natural_check.write_runs if name in natural_check.RUNS else route_check.write)(out,name)
            info=dict(pattern=name,rows=path.stat().st_size//24,dump_sha256=sha(path))
        elif name in ("rankgroups","rankmirror","rankdense","rankgap","rankpatch","rankmix","densemix"):
            import private_check
            path=tmp/(name+".bin")
            with path.open("xb") as out:
                private_check.fixture(out,name)
            info=dict(pattern=name,rows=path.stat().st_size//24,dump_sha256=sha(path))
        elif name == "wide":
            path = tmp / "wide.bin"
            info = stream_panel.wide(path)
        elif name in SHAPES:
            q,t = SHAPES[name]
            path = tmp / (name+".bin")
            with path.open("xb") as file:
                for s in range(q):
                    for p in range(t):
                        for o in range(q):
                            file.write(struct.pack("<QQQ",s,p,o))
            info = dict(rows=q*q*t, dump_sha256=sha(path), side=q, predicates=t)
        elif name == "braid":
            path=tmp/"braid.bin"
            with path.open("xb") as out:
                for s in range(15360):
                    for p in range(64):
                        out.write(struct.pack("<QQQ",s,p,2048*(p//2)+2*(s%1024)+p%2))
            info=dict(rows=983040,dump_sha256=sha(path),pattern="paired predicate interleaving")
        elif name == "skew":
            path=tmp/"skew.bin"
            with path.open("xb") as out:
                info=seeded.generate(out,1_000_000)
        elif name == "raw":
            path = args.raw.resolve(strict=True)
            require(args.rows > 0 and path.stat().st_size == 24*args.rows and
                    sha(path) == args.sha256, "unregistered raw source")
            info = dict(rows=args.rows, dump_sha256=args.sha256)
        else:
            path, info = panel.training(args.input / ("l4-pilot-"+name))
        paths[name] = path
        descriptions[name] = dict(info, oracle=info["rows"] <= args.oracle_limit)
    return paths, descriptions


def run(args):
    require(args.pairs > 0 and len(args.batches) == len(set(args.batches))
            and len(args.cases) == len(set(args.cases)), "duplicate schedule")
    binary = args.binary.resolve(strict=True)
    require(args.factor >= 0 and (not args.factor or
            (args.mode == "fixed" and args.factor & (args.factor-1) == 0)), "grid factor")
    files = [*HERE.rglob("*.rs"), HERE / "panel.py", HERE / "stream_panel.py", HERE / "page_check.py", HERE / "grid_model.py",
             HERE / "band_model.py", HERE / "overlap_model.py", HERE / "seeded.py",
             Path(__file__), HERE.parent / "contract.rs", HERE.parent / "permutations.rs",
             HERE.parent / "operations.rs"]
    with tempfile.TemporaryDirectory(prefix="tl-ordered-",dir=args.workspace) as scratch:
        tmp = Path(scratch)
        paths,data = inputs(args,tmp)
        fmt = VARIABLE if args.mode != "fixed" else GRID if args.factor else VERSION
        cfg = dict(format=fmt, mode=args.mode, factor=args.factor, data=data,
                   cap=args.cap, batches=args.batches, pairs=args.pairs,
                   deadline=args.deadline, os=platform.system(), machine=platform.machine(),
                   kernel=platform.release(), boot=panel.boot(), binary=sha(binary),
                   revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True,cwd=HERE).strip(),
                   compiler=subprocess.check_output(["rustc","+1.100.0","-vV"],text=True).splitlines(),
                   code={str(p.relative_to(HERE.parent)):sha(p) for p in sorted(files)})
        hashes, images = {}, {}
        with args.ledger.open("x") as ledger:
            def append(record):
                print(json.dumps(record,separators=(",",":")),file=ledger,flush=True)
            append(cfg)
            count = failures = 0
            for row in expected(cfg):
                count += 1
                name = row["case"]
                path = paths[name]
                image = tmp / (name+".image")
                n = data[name]["rows"]
                try:
                    if row["task"] == "build":
                        spill = tmp / (name+".tmp")
                        layout = f"grid{args.cap}x{args.factor}" if args.factor else f"pages{args.cap}"
                        if args.mode != "fixed":
                            layout = args.mode + str(args.cap)
                        row.update(panel.attempt(binary,path,"stream",layout,args.deadline,
                                                 (spill,image)))
                        row.update(image_sha256=sha(image), length=image.stat().st_size,
                                   scratch_length=spill.stat().st_size)
                        leaves = []
                        row["audit"] = page_check.validate(path,image,n,args.cap,leaves,args.factor,args.mode)
                        cuts = row["audit"].get("cuts")
                        row["predictions"] = {str(b):[predict(leaves,n,args.cap,b,i,args.factor,
                                                             SHAPES.get(name),cuts) for i in range(6)]
                                              for b in args.batches}
                    elif row["task"] == "truth":
                        row.update(panel.attempt(binary,path,"truth",n,args.deadline))
                    else:
                        require(name in images, "missing verified image")
                        row.update(panel.attempt(binary,image,"disk",row["order"],args.deadline,
                                                 (str(row["batch"]),)))
                    check(cfg,row,images,hashes)
                except Exception as error:
                    row["error"] = f"{type(error).__name__}: {error}"
                    failures += 1
                finally:
                    append(row)
            append(dict(count=count, failures=failures, boot=panel.boot(), binary=sha(binary),
                        images={name:sha(tmp/(name+".image")) for name in images}))


def replay(path):
    cfg,*rows,footer = map(json.loads, path.read_text().splitlines())
    fmt = VARIABLE if cfg.get("mode","fixed") != "fixed" else GRID if cfg.get("factor") else VERSION
    require(cfg["format"] == fmt and
            footer["count"] == len(rows) and not footer["failures"], "ledger")
    require(cfg["binary"] == footer["binary"] and cfg["boot"] == footer["boot"], "environment")
    hashes,images,records = {},{},defaultdict(list)
    for sample,plan in zip(rows,expected(cfg),strict=True):
        require(all(sample[k] == v for k,v in plan.items()), "schedule")
        check(cfg,sample,images,hashes)
        if sample["task"] == "scan":
            records[sample["case"],sample["batch"],sample["order"]].append(sample)
    require(footer["images"] == {case:r["image_sha256"] for case,r in images.items()}, "changed image")
    for (case,batch,order),started in records.items():
        events = [row["events"][0] for row in started]
        fixed = {k:v for k,v in events[0].items() if k not in ("ns","storage_bytes","file_reads")}
        require(all(all(e[k] == v for k,v in fixed.items()) for e in events), "different work")
        estimate = images[case]["predictions"][str(batch)][order]
        yield dict(case=case, permutation=ORDERS[order], n=len(events), **fixed, **estimate,
                   oracle=cfg["data"][case]["oracle"],
                   file_reads=statistics.median(e["file_reads"] for e in events),
                   ns=statistics.median(e["ns"] for e in events),
                   rss=statistics.median(row["rss"] for row in started),
                   amplification=fixed["file_read_bytes"]/fixed["file_bytes"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger",nargs="?",type=Path)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--plan",nargs="+",type=int)
    p.add_argument("--binary",type=Path)
    p.add_argument("--input",type=Path)
    p.add_argument("--workspace",type=Path)
    p.add_argument("--cases",nargs="+",choices=["ontology","citations","wide","cube","thin","skew","braid","raw"],
                   default=["ontology","citations","wide"])
    p.add_argument("--raw",type=Path)
    p.add_argument("--rows",type=int)
    p.add_argument("--sha256")
    p.add_argument("--oracle-limit",type=int,default=1_000_000)
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--cap",type=int,default=4096)
    p.add_argument("--factor",type=int,default=0)
    p.add_argument("--mode",choices=["fixed","auto","online",*band_model.MODES,*overlap_model.MODES],default="fixed")
    p.add_argument("--predicates",type=int,help="optional cardinality for analytical dimensions only")
    p.add_argument("--batches",nargs="+",type=int,default=[256,1024,4096])
    p.add_argument("--pairs",type=int,default=1)
    args = p.parse_args()
    if args.plan:
        plans = [dimensions(n,args.cap,b) for n in args.plan for b in args.batches]
        if args.factor:
            for item in plans:
                item["grid"] = {key:grid_model.bounds(item["rows"],args.cap,args.factor,item["batch"],i)
                                for i,key in enumerate(ORDERS)}
        if args.mode != "fixed":
            for item in plans:
                item["adaptive"] = grid_model.adaptive_dimensions(item["rows"],args.cap,item["batch"],
                                                                  args.mode,args.predicates)
        print(json.dumps(plans,indent=2))
        return
    if not args.replay:
        run(args)
    reports = list(replay(args.ledger))
    print(json.dumps(reports,indent=2))


if __name__ == "__main__":
    main()
