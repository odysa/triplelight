"""A81 direct vs cached clipped gathering, including a plain-MSD control."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from evidence import DUMPS, RESULTS, require
from initial_check import credits
from joint_check import width
from multi_check import choose
from ordinal_check import FACTORS, audit_factors
from pivot_check import encode_plane, vector, visits
from root_check import GRANT, audit_case, emit, keys
from sparse_check import checksum, entries, full, launch
from terminal_check import (OUT as BASE, PIN as BUILDER, PANEL as SOURCES,
                            audit as previous, coordinates, fixture)
from transport_panel import digest

PIN = "82aceb51fe95772c1d8a5cde606c5f4f721d8220"
OUT = RESULTS / "gather-a81"
PANEL = tuple(g for g in SOURCES if g!="power")
MODES = ("off","direct","carry","flat")


def inventory(ordinary,h,n):
    # Replace the single compact plane with a full one. Both images
    # also have all the untrimmed planes and identical PS delimiters.
    diff=vector(n)-vector(h)
    payload=8*((n+63)//64-(h+63)//64)
    return dict(distinct=n,grant=GRANT,total=ordinary["total"]+diff-16,
                framing=ordinary["framing"]-16,navigation=ordinary["navigation"]+diff-payload,
                replicas=ordinary["replicas"],payload=ordinary["payload"]+payload)


def plain(rows,clipped,control):
    # Independent Python serialization of the standard, unprojected shape.
    starts,codes,sigma=coordinates(rows)
    n=len(rows)
    spec=control["spec"]
    prefix=len(clipped)-8-spec["cost"]
    raw=bytearray(clipped[8:8+prefix])
    raw.extend(encode_plane(starts,0,False))
    for d in reversed(range(width(sigma))):
        raw.extend(encode_plane(codes,d,False))
        codes.sort(key=lambda x:(x>>d)&1)
    raw.extend(checksum(raw))
    bill=inventory(control["build"],spec["active"],n)
    require(len(raw)==bill["total"],bill)
    return raw,bill


def record(graph,args):
    rows=fixture(graph,args.data)
    n,s=len(rows),len({x[0] for x in rows})
    control=previous(graph,BASE,args.data)[0]["force"]
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image=(Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos=keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(graph=graph,pin=PIN,source=BUILDER,builder=digest(args.builder),
                     driver=digest(args.driver),spo=digest(spo),pos=sha256(pos).hexdigest()))
        env=dict(TL_SUCCINCT_RANK="support", TL_SUCCINCT_PIVOT="multi",TL_SUCCINCT_TERMINAL="force")
        raw,=launch([args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image],pos,env,fp)
        build=json.loads(raw)
        require(build==control["build"] and digest(image)==control["image"],graph)
        cases=list(full(rows))
        for mode in MODES:
            if mode=="flat":
                body,build=plain(rows,image.read_bytes(),control)
                image=Path(tmp)/"plain"
                image.write_bytes(body)
            emit(fp,dict(gather=mode,build=build,length=image.stat().st_size,image=digest(image)))
            opts=dict(TL_SUCCINCT_FOLD_CARRY="both", TL_SUCCINCT_FOLD_CREDIT="both",
                      TL_SUCCINCT_PREFIX_BIND="reserve", TL_SUCCINCT_TERMINAL_GATHER=mode)
            visits(args,image,n,cases,fp,opts)


def audit(graph,folder,data=None):
    old,prior,_=previous(graph,BASE,data)
    control=old["force"]
    with (BASE/f"{graph}.jsonl").open() as fp:
        base=json.loads(next(fp))
    support=choose(base["ps"],"support","multi")
    grants=1+credits(base["ps"],support,"both")
    with (folder/f"{graph}.jsonl").open() as fp:
        stream=entries(fp)
        header=next(stream)
        require((header["graph"],header["source"],header["pin"])==(graph,BUILDER,PIN),graph)
        require(all(header[k]==base[k] for k in ("spo","pos")),graph)
        require(all(len(bytes.fromhex(header[k]))==32 for k in ("builder","driver")),graph)
        cases=None
        n=base["n"]
        if graph not in DUMPS or data:
            rows=fixture(graph,data)
            cases=[d for d,_ in full(rows)]
        tables={}
        count=0
        for mode in MODES:
            item=next(stream)
            require(item["gather"]==mode and len(bytes.fromhex(item["image"]))==32,mode)
            if mode=="flat":
                bill=inventory(control["build"],control["spec"]["active"],n)
                require(item["build"]==bill and item["length"]==bill["total"],item)
                if not old["off"]["build"]["projected"]:
                    require(item["image"]==old["off"]["image"],graph)
            else:
                require(all(item[k]==control[k] for k in ("build","length","image")),item)
            tables[mode]={}
            descriptions=[]
            for _ in range(3):
                case=next(stream)
                descriptions.append(case)
                count+=audit_case(stream,item,case,tables[mode],FACTORS,None)
            if cases is None:
                cases=descriptions
            require(cases==descriptions,graph)
            audit_factors(tables[mode],grants)
            depth=width(base["sigma"])-int(mode!="flat")
            for key,row in tables[mode].items():
                require(row["source_bytes"]==prior["off"][key]["source_bytes"],(mode,key))
                require(row["read_floor"]==16*depth*row["retained"],(mode,key))
                if key[-1]=="off" and mode!="flat":
                    require(row==prior["force"][key],(mode,key))
        require(next(stream,None) is None and tables["off"]==prior["force"],graph)
        return prior["off"],tables,control["spec"]==old["price"]["spec"],count


def summarize(data):
    print("verified",sum(count for *_,count in data.values()))
    for graph,(original,tables,won,_) in data.items():
        for order in ("spo","pso"):
            n=max(k[2] for k in original)
            key=order,None,n,"seeded","refund"
            print(graph,order,won,original[key]["read_bytes"],[(m,t[key]["read_bytes"],t[key]["loaded"])
                  for m,t in tables.items()])
    for arm in ("direct","carry"):
        for control in ("off","direct","flat","prior","price"):
            stats=[0]*3
            worst=(1,None)
            for graph,(prior,tables,won,_) in data.items():
                for key,row in tables[arm].items():
                    if key[-2:]!=("seeded","refund"):
                        continue
                    old=prior if control in ("prior","price") else tables[control]
                    x,y=old[key]["read_bytes"],row["read_bytes"]
                    if control=="price" and not won:
                        y=x
                    stats[1+(y>x)-(y<x)]+=1
                    if y/x>worst[0]:
                        worst=(y/x,(graph,key,x,y))
            print(arm,control,stats,worst)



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
