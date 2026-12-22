"""A86. Verify translation changes independently of traversal work."""
import argparse
import json
from pathlib import Path

from evidence import RESULTS, require
from report_check import OUT as BASE, SHAPES, audit as reference, record

PIN = "c68b84fa2ee056be8951380aea4ff5977a78e348"
OUT = RESULTS/"roles-a86"
POLICIES = ("last","held","table")
TABLE = 16 << 10


def verify(row,base,mode):
    values=row["roles"]
    require(len(values)==12 and all(type(x)is int and x>=0 for x in values),row)
    heap,sa,pa,oa,sh,ph,oh,extra,writes,evicted,low,bytes_=values
    require(heap==(0 if mode=="last" else TABLE),row)
    require(sh<=sa<=row["rows"] and ph<=pa<=row["rows"] and oh+extra<=oa<=row["rows"],row)
    require(low<=bytes_<=row["reads"] and evicted<=writes<=oa-oh-extra,row)
    if mode!="table":
        require(not (writes or extra or evicted),row)
    require(row["reads"]<=base["reads"],row)
    trace=list(row["trace"])
    trace[7]-=heap
    require(trace==base["trace"],(row,base))
    require(row["buffered"]==base["buffered"]+heap//16+4*writes,row)
    for key in ("limit","pass","window","buy","rows","groups","predicates","sorted","offer"):
        require(row[key]==base[key],(key,row,base))


def images(path,graph):
    with (path/f"{graph}.jsonl").open() as fp:
        h=json.loads(next(fp))
        return [(k,h[k]) for k in ("unsigned","moved","source")]+[
            item for item in map(json.loads,fp) if "config" in item or "goals" in item]


def audit(graph,folder,data=None):
    prior=reference(graph,BASE,data)
    expected=images(BASE,graph)
    variants={}
    for mode in POLICIES:
        source=folder/mode
        require(images(source,graph)==expected,(graph,mode))
        variants[mode]=reference(graph,source,data,pin=PIN,role=mode)
        require(variants[mode].keys()==prior.keys(),(graph,mode))
    for key,batch in prior.items():
        for arm,base in batch.items():
            rows=[variants[mode][key][arm] for mode in POLICIES]
            for mode,row in zip(POLICIES,rows,strict=True):
                verify(row,base,mode)
            last,held,table=rows
            require(last["reads"]==held["reads"]>=table["reads"],key)
            require(last["roles"][1:]==held["roles"][1:],key)
            require(held["roles"][1:7]==table["roles"][1:7],key)
            require(table["roles"][10]==held["roles"][10],key)
            require(held["reads"]-table["reads"]==
                    held["roles"][11]-table["roles"][11],key)
    return {"off":prior,**variants}


def summarize(graph,variants):
    print(graph,12*len(variants["off"]),"new visits")
    for mode in ("compose","moved"):
        for order in ("spo","pso"):
            k=max((x for x in variants["off"] if x[:3]==(mode,order,None) and x[-1]=="refund"),
                  key=lambda x:x[3])
            for arm in ("off","match"):
                rows=[v[k][arm] for v in variants.values()]
                print(graph,mode,order,arm,[r["reads"] for r in rows],rows[-1]["roles"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph",choices=SHAPES)
    for k in ("data","output","unsigned","moved","driver"):
        parser.add_argument("--"+k,type=Path)
    args=parser.parse_args()
    if args.output:
        if not all((args.data,args.unsigned,args.moved,args.driver)):parser.error("missing workers")
        args.output.mkdir(exist_ok=True)
    for graph in (args.graph,) if args.graph else SHAPES:
        if args.output:
            for role in POLICIES:
                job=argparse.Namespace(**vars(args))
                job.output=args.output/role
                job.output.mkdir(exist_ok=True)
                record(graph,job,pin=PIN,role=role)
        summarize(graph,audit(graph,args.output or OUT,args.data))
