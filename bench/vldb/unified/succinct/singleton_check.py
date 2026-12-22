"""A84. Price and verify all implicit singleton packets against A82."""

import argparse
from pathlib import Path

import compose_check as base
from evidence import RESULTS, require

PIN = "5e14ef0f6ca9b5448285d428799557eee8774249"
OUT = RESULTS / "singleton-a84"
MODES = (*base.MODES, "singleton")
PANEL = (*base.PANEL, "identity", "offset", "straddle")


def fixture(graph,data):
    if graph=="identity":
        return [(x,0,x) for x in range(18_689)]
    if graph=="offset":
        return sorted((x%65,0,x) for x in range(16_637))
    if graph=="straddle":
        # One repeated subject falls on opposite sides of the
        # coarsest split, with every other subject unique.
        return sorted((x if x else 18_688,0,x) for x in range(18_689))
    return base.fixture(graph,data)


def audit(graph,folder,data=None):
    images,tables,count=base.audit(graph,folder,data,pin=PIN,modes=MODES,source=fixture)
    if graph in base.PANEL:
        previous,controls,_=base.audit(graph,base.OUT)
        for mode in base.MODES:
            require(images[mode]==previous[mode] and tables[mode]==controls[mode],(graph,mode))
    prior=images["compose"]
    current=images["singleton"]
    accepted=current["build"].get("singleton",False)
    require(current["length"]<=prior["length"],graph)
    if accepted:
        require(current["length"]<prior["length"],graph)
    else:
        require(current["image"]==prior["image"],graph)
    return images,tables,count


def summarize(data):
    print("checked",sum(n for _,_,n in data.values()))
    stats=[0]*3
    worst=(1,None)
    for graph,(images,tables,_) in data.items():
        item=images["singleton"]
        n=item["build"]["distinct"]
        size=[images[m]["length"] for m in MODES]
        print(graph,size,item["spec"])
        for key,row in tables["singleton"].items():
            if key[-2:]!=("seeded","refund"):
                continue
            x,y=tables["compose"][key]["read_bytes"],row["read_bytes"]
            stats[1+(y>x)-(y<x)]+=1
            if y/x>worst[0]:
                worst=y/x,(graph,key,x,y)
        if item["build"].get("singleton",False):
            for order in ("spo","pso"):
                key=order,None,n,"seeded","refund"
                print(graph,order,[tables[m][key]["read_bytes"] for m in MODES])
    print("singleton",stats,worst)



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
        base.record(args.graph,args,pin=PIN,modes=MODES,source=fixture)
    graphs=(args.graph,) if args.graph else PANEL
    summarize({g:audit(g,args.output,args.data) for g in graphs})


if __name__=="__main__":
    main()
