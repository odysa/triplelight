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

import page_check
import panel
import stream_panel
import grid_model
from panel import require

HERE = Path(__file__).resolve().parent
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")
VERSION = "tl-adaptive-disk-1"
GRID = "tl-adaptive-disk-2"
CUBE = 96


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


def predict(leaves, n, cap, batch, order, factor=0, cube=False):
    shape = dimensions(n, cap, batch)
    require(len(leaves) == shape["windows"], "window coverage")
    merge = bool(order or factor)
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
    if factor:
        stats.update(grid_model.bounds(n,cap,factor,batch,order))
        stats.update(grid_model.fences(leaves,batch,order))
        if cube and batch >= cap:
            stats["rank_peak"] = grid_model.cube_rank(leaves,CUBE,order)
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
    if task == "truth":
        require(len(record["events"]) == 6, "oracle")
        for i,e in enumerate(record["events"]):
            require(e["rows"] == n and e["order"] == i, "oracle shape")
            hashes[case,i] = e["hash"]
        return
    e, = record["events"]
    require(e["rows"] == n, "row count")
    if task == "build":
        magic = "TLGRID01" if factor else "TLPAGE01"
        require(e["magic"] == magic and e["checked"] == n and e["limit"] == cap
                and e.get("factor",0) == factor, "build")
        require(e["scratch_bytes"] == record["scratch_length"] == 0, "unexpected spill")
        require(e["image_bytes"] == record["length"] == sum(e[k] for k in
                ("payload","navigation","replicas","framing")), "image")
        layout = dimensions(n,cap,1)
        require(e["windows"] == layout["windows"] and e["directory_bytes"] == layout["directory_bytes"],
                "layout")
        require(record["audit"] == {k:layout[k] for k in ("nodes","windows","rows")}, "tree audit")
        if factor and case == "cube" and cap > 1 and n % cap == 0:
            for b,plans in record["predictions"].items():
                if int(b) >= cap:
                    require(max(p["rank_peak"] for p in plans) >= grid_model.cube_bound(CUBE,cap),
                            "cube lower bound")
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
    if factor:
        limits = grid_model.bounds(n,cap,factor,batch,order)
        require(all(forecast[key] == value for key,value in limits.items()), "grid forecast")
        require(forecast["fence_active"] <= limits["active_bound"] and
                e["peak_heads"] <= limits["head_bound"], "active strips")
        require(e["peak_pending_rows"] <= forecast["fence_pending"] <= limits["pending_bound"],
                "queued triples")
        if batch >= cap:
            require(e["file_read_bytes"] == e["file_bytes"] and e["reopened"] == 0, "single pass")
            if case == "cube":
                require(forecast["rank_peak"] - cap - 1 <= e["peak_pending_rows"] <= forecast["rank_peak"],
                        "cube rank forecast")


def inputs(args, tmp):
    paths, descriptions = {}, {}
    for name in args.cases:
        if name == "wide":
            path = tmp / "wide.bin"
            info = stream_panel.wide(path)
        elif name == "cube":
            path = tmp / "cube.bin"
            with path.open("xb") as file:
                for s in range(CUBE):
                    for p in range(CUBE):
                        for o in range(CUBE):
                            file.write(struct.pack("<QQQ",s,p,o))
            info = dict(rows=CUBE**3, dump_sha256=sha(path), side=CUBE)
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
    require(args.factor >= 0 and (not args.factor or args.factor & (args.factor-1) == 0), "grid factor")
    files = [*HERE.rglob("*.rs"), HERE / "panel.py", HERE / "stream_panel.py", HERE / "page_check.py", HERE / "grid_model.py",
             Path(__file__), HERE.parent / "contract.rs", HERE.parent / "permutations.rs",
             HERE.parent / "operations.rs"]
    with tempfile.TemporaryDirectory(prefix="tl-ordered-",dir=args.workspace) as scratch:
        tmp = Path(scratch)
        paths,data = inputs(args,tmp)
        cfg = dict(format=GRID if args.factor else VERSION, factor=args.factor, data=data, cap=args.cap, batches=args.batches, pairs=args.pairs,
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
                        row.update(panel.attempt(binary,path,"stream",layout,args.deadline,
                                                 (spill,image)))
                        row.update(image_sha256=sha(image), length=image.stat().st_size,
                                   scratch_length=spill.stat().st_size)
                        leaves = []
                        row["audit"] = page_check.validate(path,image,n,args.cap,leaves,args.factor)
                        row["predictions"] = {str(b):[predict(leaves,n,args.cap,b,i,args.factor,name=="cube") for i in range(6)]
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
    require(cfg["format"] == (GRID if cfg.get("factor") else VERSION) and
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
    p.add_argument("--cases",nargs="+",choices=["ontology","citations","wide","cube","raw"],
                   default=["ontology","citations","wide"])
    p.add_argument("--raw",type=Path)
    p.add_argument("--rows",type=int)
    p.add_argument("--sha256")
    p.add_argument("--oracle-limit",type=int,default=1_000_000)
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--cap",type=int,default=4096)
    p.add_argument("--factor",type=int,default=0)
    p.add_argument("--batches",nargs="+",type=int,default=[256,1024,4096])
    p.add_argument("--pairs",type=int,default=1)
    args = p.parse_args()
    if args.plan:
        plans = [dimensions(n,args.cap,b) for n in args.plan for b in args.batches]
        if args.factor:
            for item in plans:
                item["grid"] = {key:grid_model.bounds(item["rows"],args.cap,args.factor,item["batch"],i)
                                for i,key in enumerate(ORDERS)}
        print(json.dumps(plans,indent=2))
        return
    if not args.replay:
        run(args)
    reports = list(replay(args.ledger))
    print(json.dumps(reports,indent=2))


if __name__ == "__main__":
    main()
