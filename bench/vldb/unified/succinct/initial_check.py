"""A78 first-row select credits on clipped source planes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from evidence import DUMPS, RESULTS, require
from joint_check import width
from multi_check import (OUT as BASE, PANEL as PREVIOUS, PIN as BUILDER,
                         choose, fixture as previous_fixture)
from ordinal_check import FACTORS, audit_factors
from pivot_check import census, visits
from root_check import GRANT, audit_case, emit, keys
from sparse_check import entries, full, launch
from transport_panel import digest

PIN = "2fb1ab25da12e0ab152900b96cc41b49ce51ddab"
OUT = RESULTS / "initial-a78"
PANEL = (*PREVIOUS, "lagged", "suffix")
MODES = ("off", "interior", "relay", "both")


def fixture(graph, data):
    if graph in PREVIOUS:
        return previous_fixture(graph,data)
    if graph == "lagged":
        # Put 128 labels from the high half ahead of the first desired
        # low label in the top plane. The first probe must miss.
        return [(s,p,s%97) for s in range(12289)
                for p in (512 if s<128 else (s-128)*953%1023, 1023)]
    if graph == "suffix":
        return [(s,p,(s+p)%131) for s in range(129)
                for p in range(0 if s==0 else 924,1024)]
    raise ValueError(graph)


def record(graph, args):
    rows = fixture(graph,args.data)
    hist = census(rows)[1]
    n,s = len(rows),len({r[0] for r in rows})
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image = (Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(pin=PIN,graph=graph,source=BUILDER,builder=digest(args.builder),
                     driver=digest(args.driver),spo=digest(spo),pos=sha256(pos).hexdigest(),hist=hist))
        env = dict(TL_SUCCINCT_RANK="support",TL_SUCCINCT_PIVOT="multi")
        raw, = launch([args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image],pos,env,fp)
        emit(fp,dict(build=json.loads(raw),length=image.stat().st_size,image=digest(image)))
        cases = list(full(rows))
        for mode in MODES:
            emit(fp,dict(credit=mode))
            opts = dict(TL_SUCCINCT_FOLD_CARRY="both",TL_SUCCINCT_FOLD_CREDIT=mode)
            visits(args,image,n,cases,fp,opts)


def credits(hist,spec,mode):
    # Compute the omitted endpoint ranks by explicit counts of rows with
    # a zero lower residue, independently of the clipped-rank formula.
    k, t, lanes = spec["half"], spec["pivot"], spec["lanes"]
    low = [0] * k
    for label, count in enumerate(hist):
        q = label
        if t is not None and label >= t:
            q = t + (label-t)%lanes if label < t+len(hist)-k+lanes else label-len(hist)+k
        low[q] += count
    require(len(hist)>0 and all(low), mode)
    grants = 0
    for d in range(1,width(k)):
        matching = sum(low[::1<<d])
        grants += int(0<matching<sum(low))
    if mode in ("both","interior") and spec["pivot"]==0:
        words = hist[:len(hist)-k+lanes]
        for d in range(spec["depth"]):
            matching = sum(words[::lanes*(1<<d)])
            require(matching>0,mode)
            grants += int(matching<sum(words))
    return grants


def historical(graph, header):
    if graph not in PREVIOUS:
        return None, None
    with (BASE/f"{graph}.jsonl").open() as fp:
        stream = entries(fp)
        old = next(stream)
        require(all(header[k]==old[k] for k in ("graph","hist","spo","pos")),graph)
        saved = {}
        for item in stream:
            if "build" in item:
                policy = item["rank"],item["policy"]
                if item["reuse"]:
                    table = saved[item["rank"],item["reuse"]][1]
                else:
                    table = {}
                saved[policy] = (item,table)
            elif "goals" in item:
                key = item["order"],item["prefix"]
            elif item.get("type")=="visit":
                table[key+(item["limit"],item["source"],item["window"])] = {
                    k:v for k,v in item.items() if k!="position"}
        return saved["support","multi"],saved["support","off"][1]


def check_modes(tables,spec):
    mutable = {"read_bytes","source_bytes","word_hits","probe_words","probe_hits","initial_words"}
    for key,baseline in tables["off"].items():
        order,fixed,limit,source,_ = key
        eligible = spec["depth"] and order=="pso" and fixed is None and source=="seeded"
        for mode,table in tables.items():
            row = table[key]
            if not eligible:
                require(row==baseline,(mode,key))
                continue
            require(all(row[k]==v for k,v in baseline.items() if k not in mutable),(mode,key))
            require(row["read_bytes"]-baseline["read_bytes"] ==
                    row["source_bytes"]-baseline["source_bytes"], (mode,key))
            if limit==1:
                require(row["word_hits"]==0 and 0<=row["probe_words"]-row["probe_hits"]<=1,row)


def audit(graph,folder,data):
    with (folder/f"{graph}.jsonl").open() as fp:
        stream = entries(fp)
        header = next(stream)
        require((header["graph"],header["source"],header["pin"])==(graph,BUILDER,PIN),graph)
        require(all(len(bytes.fromhex(header[k]))==32 for k in ("spo","pos","builder","driver")),graph)
        hist=header["hist"]
        expected=None
        if graph not in DUMPS or data:
            rows=fixture(graph,data)
            require(hist==census(rows)[1] and sha256(keys(rows)).hexdigest()==header["spo"],graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest()==header["pos"],graph)
            expected=[desc for desc,_ in full(rows)]
        item=next(stream)
        require(item["length"]==item["build"]["total"] and item["build"]["groups"]==sum(hist),graph)
        spec=choose(hist,"support","multi")
        old,plain=historical(graph,header)
        if old:
            require(all(item[k]==old[0][k] for k in item),item)
        tables={}
        count=0
        for mode in MODES:
            require(next(stream)==dict(credit=mode),mode)
            tables[mode]={}
            descriptions=[]
            for _ in range(3):
                desc=next(stream)
                descriptions.append(desc)
                count+=audit_case(stream,item,desc,tables[mode],FACTORS,None)
            if expected is None:
                expected=descriptions
            require(descriptions==expected,graph)
            audit_factors(tables[mode],1+credits(hist,spec,mode))
        require(next(stream,None) is None and count==len(tables["off"])*4,graph)
        if old:
            require(tables["off"]==old[1],graph)
        check_modes(tables,spec)
        return plain,tables,count


def summarize(data):
    print("checked",sum(count for _,_,count in data.values()))
    for graph,(_,tables,_) in data.items():
        key=("pso",None,1,"seeded","refund")
        fields=("initial_words","probe_words","probe_hits","read_bytes")
        print(graph, [[tables[m][key][k] for k in fields] for m in MODES])
    for mode in MODES:
        for control in ("off","plain"):
            stats=[0]*3
            worst=0,None
            for graph,(plain,tables,_) in data.items():
                old=plain if control=="plain" else tables["off"]
                if old is None:
                    continue
                for key,row in tables[mode].items():
                    if key[-2:]!=("seeded","refund"):
                        continue
                    x,y=old[key]["read_bytes"],row["read_bytes"]
                    stats[1+(y>x)-(y<x)]+=1
                    if y/x>worst[0]:
                        worst=y/x,(graph,key,x,y)
            print(mode,control,stats,worst)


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
