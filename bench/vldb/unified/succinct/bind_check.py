"""A79 fixed-predicate inverse binding. Whole-feed comparisons only."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from evidence import DUMPS, RESULTS, require
from initial_check import OUT as BASE, PANEL as ORIGINAL, fixture as source_rows, BUILDER
from ordinal_check import FACTORS, audit_factors
from pivot_check import visits
from root_check import GRANT, LIMITS, audit_case, emit, keys
from sparse_check import entries, launch
from transport_panel import digest

PIN = "565231cdd3f5b9e20f3296bf6804e9ded386ba55"
OUT = RESULTS / "bind-a79"
MODES = ("off", "left", "affine", "both")
RESERVE = RESULTS / "bind-a79b"
RELEASES = {
    "binding": (PIN, MODES, OUT),
    "reserve": ("f7b6a18f51f5f2e3187e732773980e0d6d3c472d", ("off","guarded","reserve"), RESERVE),
}


PANEL = (*ORIGINAL,"trap","bridge")
DRAIN = "drain"


def fixture(graph,data):
    if graph in ORIGINAL:
        return source_rows(graph,data)
    # Four even labels align the p=3 cut four bits into word zero.
    # Exactly 128 preceding labels on the last plane align that cut.
    if graph=="trap":
        ps=[0,2,4,6]+[3]*4+[7]*504+[1]*123+[5,3]
    elif graph==DRAIN:
        ps=[0,2,4,6,3]+[7]*59+[1]*187+[5,3]
    elif graph=="bridge":
        ps=[0,2,4,6,3]+[7]*59+[3]+[1]*123+[5]
    else:
        raise ValueError(graph)
    return [(s,p,0) for s,p in enumerate(ps)]


def fixed(rows,graph):
    pso = sorted((p,s,o) for s,p,o in rows)
    c = Counter(row[0] for row in pso)
    ps = sorted(c)
    tape = keys(pso)
    digest = sha256(tape).hexdigest()
    # Ties broken by first occurrence in PSO, hence smallest raw ID.
    policies = (ps[0], ps[-1], min(c,key=c.get), max(c,key=c.get), ps[len(ps)//2])
    if graph not in ORIGINAL:
        policies=(3,)
    for label in sorted(set(policies)):
        matches = [s for p,s,_ in pso if p == label]
        hits = c[label]
        limits = sorted({hits, *(k for k in LIMITS if k<hits)})
        if graph not in ORIGINAL:
            limits=range(1,hits+1)
        goals = [[k,len(set(matches[:k])),1] for k in limits]
        desc = dict(order="pso", prefix=label, feed="full", hits=hits,
                    source_sha256=digest, goals=goals)
        yield desc, tape


def record(graph, args):
    pin,modes,_=RELEASES[args.panel]
    rows = fixture(graph,args.data)
    n,s = len(rows),len({r[0] for r in rows})
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image = (Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(pin=pin,graph=graph,source=BUILDER,builder=digest(args.builder),
                     driver=digest(args.driver),spo=digest(spo),pos=sha256(pos).hexdigest()))
        env = dict(TL_SUCCINCT_RANK="support",TL_SUCCINCT_PIVOT="multi") if graph in ORIGINAL else {}
        raw, = launch([args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image],pos,env,fp)
        emit(fp,dict(build=json.loads(raw),length=image.stat().st_size,image=digest(image)))
        cases = list(fixed(rows,graph))
        for mode in modes:
            emit(fp,dict(bind=mode,cases=len(cases)))
            opts = dict(TL_SUCCINCT_FOLD_CARRY="both",TL_SUCCINCT_FOLD_CREDIT="both",
                        TL_SUCCINCT_PREFIX_BIND=mode)
            visits(args,image,n,cases,fp,opts)


def control(graph, header, item):
    with (BASE/f"{graph}.jsonl").open() as fp:
        stream = entries(fp)
        old = next(stream)
        require(all(header[k]==old[k] for k in ("graph","spo","pos")),graph)
        require(item==next(stream),item)
        require(next(stream)==dict(credit="off"),graph)
        table={}
        for _ in range(3):
            desc=next(stream)
            audit_case(stream,item,desc,table,FACTORS,None)
        require(desc["prefix"] is not None and desc["order"]=="pso",desc)
        return desc,{k:v for k,v in table.items() if k[1] is not None}


def check_modes(tables):
    mutable={"read_bytes","source_bytes","word_hits","probe_hits","probe_words"}
    for key,old in tables["off"].items():
        source=key[3]
        for mode,table in tables.items():
            row=table[key]
            if source in ("scalar","stream"):
                require(row==old,(mode,key))
                continue
            require(all(row[k]==v for k,v in old.items() if k not in mutable),(mode,key))
            delta=row["source_bytes"]-old["source_bytes"]
            require(row["read_bytes"]-old["read_bytes"]==delta,(mode,key))
            # A pure affine or unprobed binding either leaves the cursor
            # unchanged or eliminates a select on the same source plane.
            if mode in ("affine","guarded","reserve") or source in ("ordinal","rank"):
                require(delta<=0,(mode,key))


def audit(graph,folder,data,panel="binding"):
    pin,modes,_=RELEASES[panel]
    with (folder/f"{graph}.jsonl").open() as fp:
        stream=entries(fp)
        header=next(stream)
        require((header["graph"],header["source"],header["pin"])==(graph,BUILDER,pin),graph)
        require(all(len(bytes.fromhex(header[k]))==32 for k in ("spo","pos","builder","driver")),graph)
        expected=None
        if graph not in DUMPS or data:
            rows=fixture(graph,data)
            expected=[desc for desc,_ in fixed(rows,graph)]
            require(sha256(keys(rows)).hexdigest()==header["spo"],graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest()==header["pos"],graph)
        item=next(stream)
        if graph in ORIGINAL:
            desc,old=control(graph,header,item)
        else:
            desc,old=expected[-1],{}
            require(item["length"]==item["build"]["total"] and item["build"]["distinct"]==len(rows),graph)
        tables={}
        count=0
        for mode in modes:
            line=next(stream)
            cases=line["cases"]
            require(line==dict(bind=mode,cases=cases) and 1<=cases<=5,line)
            descriptions=[]
            tables[mode]={}
            for _ in range(cases):
                case=next(stream)
                require(case["source_sha256"]==desc["source_sha256"] and case["order"]=="pso",case)
                require(case["prefix"] is not None and case["feed"]=="full",case)
                descriptions.append(case)
                count+=audit_case(stream,item,case,tables[mode],FACTORS,None)
            if expected is None:
                expected=descriptions
            prefixes=[case["prefix"] for case in descriptions]
            require(prefixes==sorted(set(prefixes)) and expected==descriptions,graph)
            require(descriptions[-1]==desc,graph)
            audit_factors(tables[mode],0)
        require(next(stream,None) is None and count==len(tables["off"])*len(modes),graph)
        require(all(tables["off"][k]==v for k,v in old.items()),graph)
        check_modes(tables)
        if panel=="reserve":
            prior,_=audit(graph,OUT,data)
            require(tables["off"]==prior["off"],graph)
            for key,row in tables["reserve"].items():
                guarded=tables["guarded"][key]
                if key[3] in ("scalar","stream","rank","ordinal"):
                    require(row==guarded,key)
                else:
                    require(row["probe_words"]>=guarded["probe_words"],key)
        return tables,count


def summarize(data,panel="binding"):
    _,modes,_=RELEASES[panel]
    print("checked",sum(count for _,count in data.values()))
    print("fixed",sum(len({k[1] for k in tables["off"]}) for tables,_ in data.values()))
    for source in ("rank","seeded"):
        for mode in modes[1:]:
            stats=[0]*3
            strongest=(1,None)
            worst=(1,None)
            for graph,(tables,_) in data.items():
                wins=0
                for key,row in tables[mode].items():
                    if key[-2:]!=(source,"refund"):
                        continue
                    x,y=tables["off"][key]["read_bytes"],row["read_bytes"]
                    stats[1+(y>x)-(y<x)]+=1
                    if y/x<strongest[0]:
                        strongest=(y/x,(graph,key,x,y))
                    if y/x>worst[0]:
                        worst=(y/x,(graph,key,x,y))
                    wins+=int(y<x)
                if wins and graph in DUMPS:
                    print("real",graph,source,mode,wins)
            print(source,mode,stats,strongest,worst)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=(*PANEL,DRAIN))
    parser.add_argument("--data", type=Path)
    parser.add_argument("--builder", type=Path)
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--panel", choices=RELEASES, default="binding")
    parser.add_argument("--output", type=Path)
    args=parser.parse_args()
    if args.output is None:
        args.output=RELEASES[args.panel][2]
    if args.builder or args.driver:
        if not (args.builder and args.driver and args.graph):
            parser.error("recording needs one graph and both executables")
        args.output.mkdir(parents=True, exist_ok=True)
        record(args.graph,args)
    graphs=(args.graph,) if args.graph else PANEL
    summarize({g:audit(g,args.output,args.data,args.panel) for g in graphs},args.panel)


if __name__=="__main__":
    main()
