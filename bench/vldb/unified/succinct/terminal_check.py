"""A80 weighted terminal clipping. Independent occupancy, bytes and PSO/SPO prefixes."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile

from evidence import DUMPS, RESULTS, require
from initial_check import credits
from joint_check import width
from multi_check import choose, fixture as pilot
from ordinal_check import FACTORS, audit_factors
from pivot_check import census, encode_plane, vector, visits
from root_check import GRANT, audit_case, emit, keys
from sparse_check import checksum, entries, full, launch
from ternary_panel import price as ternary_price
from transport_panel import digest

PIN = "58eb8346ac72402ede15d461729099ef6447b929"
OUT = RESULTS / "terminal-a80"
PANEL = ("ontology","citations","thin","pairs","skew","dense","tiny","power")
MODES = ("off","first","last","force","price")


def fixture(graph,data):
    if graph in DUMPS:
        return pilot(graph,data)
    size=18_689
    if graph=="thin":
        return [(x if x else 1, 0, x) for x in range(size)]
    if graph=="pairs":
        return sorted([(s,0,s) for s in range(16_384)]+
                      [(s,0,16_384+s) for s in range(size-16_384)])
    if graph=="skew":
        return [(x if x else 1,(x//257)%5,x) for x in range(size)]+[
            (size+i,i%131,0 if i%9 else size-1) for i in range(size)]
    if graph=="dense":
        return [(s,0,i) for s in range(64) for i in range(587)]
    if graph in ("tiny","power"):
        return [(i,0,i) for i in range(3 if graph=="tiny" else 8192)]
    raise ValueError(graph)


def coordinates(rows):
    triples=sorted((p,s,o) for s,p,o in rows)
    alphabet={o:i for i,o in enumerate(sorted({r[2] for r in rows}))}
    codes=[]
    starts=[]
    group=None
    for p,s,o in triples:
        starts.append(int(group!=(p,s)))
        group=p,s
        codes.append(alphabet[o])
    return starts,codes,len(alphabet)


def projection(starts,codes,sigma):
    # Count live projection nodes and occupied right children from
    # explicit shifted identifiers within each sorted source row.
    n=len(codes)
    a=[sum(starts)]
    rights=[]
    for d in reversed(range(width(sigma))):
        active=right=0
        previous=None
        for x,first in zip(codes,starts,strict=True):
            key=x>>d
            if first or key!=previous:
                active+=1
                right+=key&1
                previous=key
        a.append(active)
        rights.append(right)
    require(a[-1]==n,"repeated triple")
    prices,_=ternary_price(a,rights)
    return dict(active=a,rights=rights,alternative=min(prices))


def book(period,r,t):
    selected={int(f"{i:0{width(period)}b}"[::-1],2) for i in range(t,t+r)}
    return [(q,b,q in selected) for q in range(period) for b in range(1+(q in selected))]


def geometry(sigma):
    if sigma<3:
        return None
    k=1<<(width(sigma)-1)
    c=min(k,64)
    r=(sigma-k+k//c-1)//(k//c)
    if r==c:
        return None
    return c,r


def price(hist,n,sigma,alternative,mode):
    if mode=="off" or geometry(sigma) is None:
        return None
    c,r=geometry(sigma)
    candidates=[]
    for t in range(c-r+1):
        profile=book(c,r,t)
        h=sum(f for f,(_,_,paired) in zip(hist,profile,strict=True) if paired)
        candidates.append((h,t))
    best={"first":candidates[0],"last":candidates[-1]}.get(mode,min(candidates))
    h,t=best
    cost=16+width(sigma)*vector(n)+vector(h)
    if mode=="price" and cost>=alternative:
        return None
    return dict(first=t,pairs=r,period=c,active=h,cost=cost)


def reconstruct(ordinary,projected,alternative,starts,codes,sigma,spec):
    if spec is None:
        return ordinary
    offset=8*int(projected)
    stop=len(ordinary)-8-alternative+offset
    raw=bytearray(b"TLSUCC22"+ordinary[offset:stop])
    raw.extend(struct.pack("<Q",spec["first"]))
    raw.extend(encode_plane(starts,0,False))
    c,r=spec["period"],spec["pairs"]
    table=book(c,r,spec["first"])
    sequence=[]
    for x in codes:
        block,i=divmod(x,len(table))
        q,bit,selected=table[i]
        sequence.append((2*(block*c+q)+bit,selected))
    for d in reversed(range(1,width(sigma))):
        raw.extend(encode_plane([x for x,_ in sequence],d,False))
        sequence.sort(key=lambda v:(v[0]>>d)&1)
    positions=[i for i,(_,selected) in enumerate(sequence) if selected]
    require(len(positions)==spec["active"] and positions[-1]-positions[0]+1==len(positions),spec)
    raw.extend(encode_plane([sequence[i][0] for i in positions],0,False))
    raw.extend(checksum(raw))
    return raw


def profile(rows):
    starts,codes,sigma=coordinates(rows)
    occ=projection(starts,codes,sigma)
    geom=geometry(sigma)
    hist=[0]*sum(geom or ())
    if geom:
        for x in codes:
            hist[x%len(hist)]+=1
    return starts,codes,dict(n=len(rows),sigma=sigma,weight=hist,ps=census(rows)[1],**occ)


def record(graph,args):
    rows=fixture(graph,args.data)
    n,s=len(rows),len({r[0] for r in rows})
    starts,codes,meta=profile(rows)
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image=(Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos=keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(pin=PIN,graph=graph,builder=digest(args.builder),
                     driver=digest(args.driver),spo=digest(spo),pos=sha256(pos).hexdigest(),
                     **meta))
        cases=list(full(rows))
        seen={}
        for mode in MODES:
            env=dict(TL_SUCCINCT_RANK="support",TL_SUCCINCT_PIVOT="multi",
                     TL_SUCCINCT_TERMINAL=mode)
            cmd=[args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image]
            raw,=launch(cmd,pos,env,fp)
            body=image.read_bytes()
            build=json.loads(raw)
            if mode=="off":
                ordinary=body
                projected=build["projected"]
            spec=price(meta["weight"],n,meta["sigma"],meta["alternative"],mode)
            expected=reconstruct(ordinary,projected,meta["alternative"],starts,codes,meta["sigma"],spec)
            hashed=sha256(body).hexdigest()
            duplicate=seen.get(hashed)
            verify,=launch([args.builder,"verify",image,str(GRANT>>20)],b"",{},fp)
            emit(fp,dict(mode=mode,image=hashed,reconstructed=sha256(expected).hexdigest(),
                         length=len(body),build=build,spec=spec,verify=json.loads(verify),reuse=duplicate))
            require(body==expected,(graph,mode))
            if duplicate is None:
                opts=dict(TL_SUCCINCT_FOLD_CARRY="both",TL_SUCCINCT_FOLD_CREDIT="both",
                          TL_SUCCINCT_PREFIX_BIND="reserve")
                visits(args,image,n,cases,fp,opts)
                seen[hashed]=mode
            image.unlink()


def audit(graph,folder,data=None):
    with (folder/f"{graph}.jsonl").open() as fp:
        stream=entries(fp)
        header=next(stream)
        require((header["graph"],header["pin"])==(graph,PIN),graph)
        require(all(len(bytes.fromhex(header[k]))==32 for k in ("spo","pos","builder","driver")),graph)
        expected=None
        n,sigma,alt=header["n"],header["sigma"],header["alternative"]
        if graph in DUMPS:
            require(DUMPS[graph]==(n,header["spo"]),graph)
        if graph not in DUMPS or data:
            rows=fixture(graph,data)
            _,_,meta=profile(rows)
            require(all(header[k]==v for k,v in meta.items()),graph)
            require(sha256(keys(rows)).hexdigest()==header["spo"],graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest()==header["pos"],graph)
            expected=[desc for desc,_ in full(rows)]
        require(alt==min(ternary_price(header["active"],header["rights"])[0]),graph)
        require(sum(header["ps"])==header["active"][0] and n==header["active"][-1],graph)
        hist=header["weight"]
        require(len(hist)==sum(geometry(sigma) or ()) and (not hist or sum(hist)==n),graph)
        support=choose(header["ps"],"support","multi")
        grants=1+credits(header["ps"],support,"both")
        images,tables,seen={},{},{}
        count=0
        for mode in MODES:
            item=next(stream)
            images[mode]=item
            build=item["build"]
            size=item["length"]
            spec=price(hist,n,sigma,alt,mode)
            require(item["spec"]==spec and item["mode"]==mode,item)
            require(item["verify"]==dict(action="verify",distinct=n,total=size,grant=GRANT),item)
            require(item["image"]==item["reconstructed"] and len(bytes.fromhex(item["image"]))==32,item)
            require(size==build["total"]==sum(build[k] for k in ("payload","navigation","framing","replicas")),item)
            require(build["distinct"]==n==build["pos_records"]==build["spo_records"],item)
            require(build["groups"]==sum(header["ps"]) and build["alphabet"][2]==sigma,item)
            require(build.get("clipped",False)==bool(spec) and not (spec and build["projected"]),item)
            require(size-images["off"]["length"]==(spec["cost"]-alt if spec else 0),item)
            if mode=="price":
                require(size==min(images[k]["length"] for k in ("off","force")),item)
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
                if spec is not None:
                    require(row["initial_groups"]==row["groups"] and row["loaded"]==0,(mode,key))
        require(next(stream,None) is None,graph)
        return images,tables,count


def summarize(data):
    print("checked",sum(n for _,_,n in data.values()))
    for graph,(images,tables,_) in data.items():
        spec=images["force"]["spec"]
        print(graph, [images[m]["length"] for m in MODES],spec)
        n=images["off"]["build"]["distinct"]
        for order in ("spo","pso"):
            for window in ("off","refund"):
                key=order,None,n,"seeded",window
                print(graph,order,window,[tables[m][key]["read_bytes"] for m in ("off","force","price")])
    for mode in ("force","price"):
        for window in ("off","refund"):
            stats=[0]*3
            worst=(1,None)
            for graph,(_,tables,_) in data.items():
                for key,row in tables[mode].items():
                    if key[-2:]!=("seeded",window):
                        continue
                    x,y=tables["off"][key]["read_bytes"],row["read_bytes"]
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
