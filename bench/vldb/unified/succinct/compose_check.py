"""A82 mixed projection and terminal clipping. Includes the two forcing controls."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from compose_code import choose, encode, projections
from evidence import DUMPS, RESULTS, require
from initial_check import credits
from multi_check import choose as pivot
from ordinal_check import FACTORS, audit_factors
from pivot_check import visits
from root_check import GRANT, audit_case, emit, keys
from sparse_check import entries, full, launch
from terminal_check import (OUT as BASE, PANEL as SOURCES, fixture as original,
                            geometry, profile, ternary_price)
from transport_panel import digest

PIN = "ac10ec34b36422870084f6e675951f28e6f5699a"
OUT = RESULTS / "compose-a82"
GROUPS = dict(aligned=65, binary=64, drift=67)
PANEL = (*GROUPS,*SOURCES)
MODES = ("off","price","project","compose")


def fixture(graph,data):
    stride=GROUPS.get(graph)
    if stride:
        return sorted((x%stride,0,x) for x in range(65*256))
    return original(graph,data)


def inventory(rows):
    starts,codes,meta=profile(rows)
    return starts,codes,dict(meta,coarse=projections(meta,starts,codes))


def record(graph,args,*,pin=PIN,modes=MODES,source=fixture):
    rows=source(graph,args.data)
    n,s=len(rows),len({r[0] for r in rows})
    starts,codes,meta=inventory(rows)
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image=(Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos=keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(pin=pin,graph=graph,builder=digest(args.builder),
                     driver=digest(args.driver),spo=digest(spo),pos=sha256(pos).hexdigest(),
                     **meta))
        cases=list(full(rows))
        seen={}
        for mode in modes:
            env=dict(TL_SUCCINCT_RANK="support",TL_SUCCINCT_PIVOT="multi",
                     TL_SUCCINCT_TERMINAL=mode)
            cmd=[args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image]
            raw,=launch(cmd,pos,env,fp)
            body=image.read_bytes()
            build=json.loads(raw)
            if mode=="off":
                ordinary=body
                projected=build["projected"]
            spec=choose(meta,mode)
            expected=encode(ordinary,projected,meta,starts,codes,spec)
            hashed=sha256(body).hexdigest()
            verify,=launch([args.builder,"verify",image,str(GRANT>>20)],b"",{},fp)
            emit(fp,dict(mode=mode,image=hashed,reconstructed=sha256(expected).hexdigest(),
                         length=len(body),build=build,spec=spec,verify=json.loads(verify),
                         reuse=seen.get(hashed)))
            require(body==expected,(graph,mode))
            if hashed not in seen:
                opts=dict(TL_SUCCINCT_FOLD_CARRY="both", TL_SUCCINCT_FOLD_CREDIT="both",
                          TL_SUCCINCT_PREFIX_BIND="reserve", TL_SUCCINCT_TERMINAL_GATHER="carry")
                visits(args,image,n,cases,fp,opts)
                seen[hashed]=mode
            image.unlink()


def audit(graph,folder,data=None,*,pin=PIN,modes=MODES,source=fixture):
    pinned={}
    if graph in SOURCES:
        with (BASE/f"{graph}.jsonl").open() as fp:
            for row in entries(fp):
                if isinstance(row,dict) and "mode" in row:
                    pinned[row["mode"]]=row["image"]
    with (folder/f"{graph}.jsonl").open() as fp:
        stream=entries(fp)
        header=next(stream)
        require((header["graph"],header["pin"])==(graph,pin),graph)
        require(all(len(bytes.fromhex(header[k]))==32 for k in ("spo","pos","builder","driver")),graph)
        expected=None
        n,sigma,alt=header["n"],header["sigma"],header["alternative"]
        if graph in DUMPS:
            require(DUMPS[graph]==(n,header["spo"]),graph)
        if graph not in DUMPS or data:
            rows=source(graph,data)
            _,_,meta=inventory(rows)
            require(all(header[k]==v for k,v in meta.items()),graph)
            require(sha256(keys(rows)).hexdigest()==header["spo"],graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest()==header["pos"],graph)
            expected=[desc for desc,_ in full(rows)]
        require(alt==min(ternary_price(header["active"],header["rights"])[0]),graph)
        require(sum(header["ps"])==header["active"][0] and n==header["active"][-1],graph)
        hist=header["weight"]
        require(len(hist)==sum(geometry(sigma) or ()) and (not hist or sum(hist)==n),graph)
        support=pivot(header["ps"],"support","multi")
        grants=1+credits(header["ps"],support,"both")
        images,tables,seen={},{},{}
        count=0
        for mode in modes:
            item=next(stream)
            images[mode]=item
            build=item["build"]
            size=item["length"]
            spec=choose(header,mode)
            require(item["spec"]==spec and item["mode"]==mode,item)
            if mode in pinned:
                require(item["image"]==pinned[mode],item)
            require(item["verify"]==dict(action="verify",distinct=n,total=size,grant=GRANT),item)
            require(item["image"]==item["reconstructed"] and len(bytes.fromhex(item["image"]))==32,item)
            require(size==build["total"]==sum(build[k] for k in ("payload","navigation","framing","replicas")),item)
            require(build["distinct"]==n==build["pos_records"]==build["spo_records"],item)
            require(build["groups"]==sum(header["ps"]) and build["alphabet"][2]==sigma,item)
            require(build.get("clipped",False)==bool(spec),item)
            if spec:
                require(build["projected"]==("depth" in spec),item)
            require(build.get("singleton",False)==bool(spec and spec.get("singleton")),item)
            require(size-images["off"]["length"]==(spec["cost"]-alt if spec else 0),item)
            if mode=="compose":
                require(size==min(images[k]["length"] for k in ("off","price","project")),item)
            require(item["reuse"]==seen.get(item["image"]),item)
            if item["reuse"] is not None:
                require(build==images[item["reuse"]]["build"],item)
                tables[mode]=tables[item["reuse"]]
                continue
            seen[item["image"]]=mode
            tables[mode]={}
            descriptions=[]
            for _ in range(3):
                desc=next(stream)
                descriptions.append(desc)
                count+=audit_case(stream,item,desc,tables[mode],FACTORS,None)
            if expected is None:
                expected=descriptions
            require(expected==descriptions,graph)
            audit_factors(tables[mode],grants)
            for key,row in tables[mode].items():
                require(row["source_bytes"]==tables["off"][key]["source_bytes"],(mode,key))
        require(next(stream,None) is None,graph)
        return images,tables,count


def summarize(data):
    print("checked",sum(n for _,_,n in data.values()))
    for graph,(images,tables,_) in data.items():
        print(graph,[images[m]["length"] for m in MODES],images["project"]["spec"])
        n=images["off"]["build"]["distinct"]
        for order in ("spo","pso"):
            key=order,None,n,"seeded","refund"
            print(graph,order,[tables[m][key]["read_bytes"] for m in MODES])
    for mode in ("project","compose"):
        for window in ("off","refund"):
            stats=[0]*3
            worst=(1,None)
            for graph,(_,tables,_) in data.items():
                for key,row in tables[mode].items():
                    if key[-2:]!=("seeded",window):
                        continue
                    x,y=tables["price"][key]["read_bytes"],row["read_bytes"]
                    stats[1+(y>x)-(y<x)]+=1
                    if y/x>worst[0]:
                        worst=y/x,(graph,key,x,y)
            print(mode,window,stats,worst)



def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=PANEL)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--builder", type=Path)
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--output", type=Path, default=OUT)
    args=parser.parse_args()
    if args.builder or args.driver:
        if not (args.builder and args.driver and args.graph):
            parser.error("recording needs one graph and both executables")
        args.output.mkdir(parents=True, exist_ok=True)
        record(args.graph,args)
    graphs=(args.graph,) if args.graph else PANEL
    summarize({g:audit(g,args.output,args.data) for g in graphs})


if __name__=="__main__":
    main()
