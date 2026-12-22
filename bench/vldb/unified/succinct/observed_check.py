"""A83 root-only observed scalar credit against every distinct A82 image."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from compose_check import (MODES, OUT as BASE, PANEL, PIN as BUILDER, audit as previous,
                           fixture)
from evidence import DUMPS, RESULTS, require
from initial_check import credits
from multi_check import choose
from ordinal_check import FACTORS, audit_factors
from pivot_check import visits
from root_check import GRANT, audit_case, emit, keys
from sparse_check import entries, full, launch
from transport_panel import digest

PIN = "72f64dc2794d19275703220d1915e312ddb2ed66"
OUT = RESULTS / "observed-a83"


def record(graph,args):
    rows=fixture(graph,args.data)
    n,s=len(rows),len({r[0] for r in rows})
    images,_,_=previous(graph,BASE,args.data)
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image=(Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos=keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(pin=PIN,construction=BUILDER,graph=graph,builder=digest(args.builder),
                     driver=digest(args.driver),spo=digest(spo),pos=sha256(pos).hexdigest()))
        cases=list(full(rows))
        for mode,item in images.items():
            if item["reuse"] is not None:
                continue
            env=dict(TL_SUCCINCT_RANK="support",TL_SUCCINCT_PIVOT="multi",
                     TL_SUCCINCT_TERMINAL=mode)
            cmd=[args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image]
            raw,=launch(cmd,pos,env,fp)
            opts=dict(TL_SUCCINCT_FOLD_CARRY="both",TL_SUCCINCT_FOLD_CREDIT="both",
                      TL_SUCCINCT_PREFIX_BIND="reserve",TL_SUCCINCT_TERMINAL_GATHER="carry",
                      TL_SUCCINCT_ROOT_CREDIT="observe")
            build=json.loads(raw)
            emit(fp,dict(mode=mode,image=digest(image),length=image.stat().st_size,build=build,
                         credit=opts["TL_SUCCINCT_ROOT_CREDIT"]))
            require(build==item["build"] and digest(image)==item["image"],(graph,mode))
            visits(args,image,n,cases,fp,opts)
            image.unlink()


def paired(row,control):
    if row["window"]!="refund":
        require(row==control,row)
        return
    for key in ("rows","groups","retained","initial_groups","tracked_predicates","source_bytes"):
        require(row[key]==control[key],(key,row))
    for key in ("word_hits","probe_hits","probe_words"):
        require(row.get(key)==control.get(key),(key,row))
    n=row["retained"]
    old=control["read_floor"]
    require(row["read_floor"]>=old,row)
    if n:
        require(old%n==0 and old//n*row["consumed"]==row["recovered"],row)
    else:
        require(row["read_floor"]==row["recovered"]==0,row)
    # Subtract redeemed loaded units to isolate scalar spending.
    actual=row["read_floor"]-row["recovered"]
    paid=row["read_bytes"]-row["source_bytes"]-row["plan_reads"]-row["load_reads"]
    require(0<=actual<=paid,row)


def audit(graph,folder,data=None):
    old,prior,total=previous(graph,BASE,data)
    with (BASE/f"{graph}.jsonl").open() as fp:
        meta=json.loads(next(fp))
        descriptions=[row for row in entries(fp) if "goals" in row]
    support=choose(meta["ps"],"support","multi")
    grants=1+credits(meta["ps"],support,"both")
    with (folder/f"{graph}.jsonl").open() as fp:
        stream=entries(fp)
        header=next(stream)
        require((header["pin"],header["construction"],header["graph"])==(PIN,BUILDER,graph),graph)
        require(all(header[k]==meta[k] for k in ("spo","pos","builder")),graph)
        require(len(bytes.fromhex(header["driver"]))==32,graph)
        expected=None
        if graph not in DUMPS or data:
            expected=[d for d,_ in full(fixture(graph,data))]
        tables={}
        count=0
        case=0
        for mode in MODES:
            control=old[mode]
            if control["reuse"] is not None:
                tables[mode]=tables[control["reuse"]]
                continue
            item=next(stream)
            require(all(item[k]==control[k] for k in ("mode","image","length","build")),item)
            require(item["credit"]=="observe",item)
            tables[mode]={}
            for i in range(3):
                desc=next(stream)
                require(desc==descriptions[case],desc)
                if expected:
                    require(desc==expected[i],desc)
                case+=1
                count+=audit_case(stream,item,desc,tables[mode],FACTORS,None,observed=True)
            audit_factors(tables[mode],grants)
            require(tables[mode].keys()==prior[mode].keys(),graph)
            for key,row in tables[mode].items():
                paired(row,prior[mode][key])
        require(next(stream,None) is None and case==len(descriptions) and count==total,graph)
        return old,prior,tables,count


def summarize(data):
    print("checked",sum(n for _,_,_,n in data.values()))
    for graph,(images,prior,tables,_) in data.items():
        n=images["off"]["build"]["distinct"]
        for order in ("spo","pso"):
            key=order,None,n,"seeded","refund"
            for mode in MODES:
                if images[mode]["reuse"] is not None:
                    continue
                print(graph,order,mode,[(x[mode][key]["read_bytes"],x[mode][key]["consumed"])
                                        for x in (prior,tables)])
    for mode in MODES:
        for baseline in (mode,"price") if mode=="compose" else (mode,):
            stats=[0]*3
            worst=(1,None)
            for graph,(_,prior,tables,_) in data.items():
                for key,row in tables[mode].items():
                    if key[-2:]!=("seeded","refund"):
                        continue
                    x,y=prior[baseline][key]["read_bytes"],row["read_bytes"]
                    stats[1+(y>x)-(y<x)]+=1
                    if y/x>worst[0]:
                        worst=y/x,(graph,key,x,y)
            print(mode,baseline,stats,worst)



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
