"""A95. Extend reverse rent to dense bisections and retain all A92 controls."""

import argparse
from pathlib import Path

import pipe_check as prior
import projection_pipe as projected
from evidence import RESULTS, require

PIN = "6204b6c26d57cbc69f2db6085b2dea8396e4bcbf"
ARCHIVE = RESULTS / "pipe-a95"
EXTRA = ("alternating","one-hole","quarter-less","quarter-more","left","right","fragmented")
METHODS = (*prior.MODES,"tree","tree-quarter")


def fixture(graph, data):
    if graph not in EXTRA:
        return prior.rows_for(graph,data) if data is not None or graph in prior.SYNTHETIC else None
    n = 32768
    rows = []
    for i in range(n):
        # The two quarter cases differ by two subjects, flipping the
        # ordinary bisection guard while retaining the same background.
        active = {
            "alternating": i % 2 == 0,
            "one-hole": i != n-2,
            "quarter-less": i % 4 == 0 and i != 0,
            "quarter-more": i % 4 == 0 or i == 1,
            "left": i < n//2,
            "right": i >= n//2,
            "fragmented": i//512 % 4 == 0 or i % 31 == 0,
        }[graph]
        s = i*541 if i+1 < n else prior.HIGH
        rows.append((s,i*719 % 4093,i+1))
        if active:
            rows.append((s,prior.HIGH,0))
    return rows


def requests(rows,graph):
    return prior.lookup(rows, "wide" if graph in EXTRA else graph)


def admits(layout,query,mode,subjects):
    if mode.startswith("tree"):
        return 0 < query["length"] < subjects
    return projected.accepts(layout,query,mode,subjects)


def check(row, base, **kwargs):
    if row["mode"].startswith("tree"):
        shadow = row | dict(mode={"tree":"paid","tree-quarter":"quarter"}[row["mode"]])
        prior.verify(shadow,base,**kwargs)
        receipt = row["receipt"]
        if any(receipt[4:7]):
            beta = 1 if row["mode"] == "tree" else 4
            require(receipt[3] >= beta * (16 << 10), row)
        if row["limit"] <= 1:
            require(row["reads"] == base["reads"] and not any(row["receipt"][4:10]), row)
    else:
        prior.verify(row,base,**kwargs)


def audit(graph,folder=ARCHIVE,data=None):
    rows = fixture(graph,data)
    results = {}
    for layout in ("flat","stream"):
        trial = prior.validate(folder,layout,graph,rows,pin=PIN,admits=admits,
                               checker=check,methods=METHODS,requests=requests)
        head, builds, queries, ledgers = trial
        if graph not in EXTRA:
            archived = prior.validate(projected.ARCHIVE,layout,graph,None,
                                      pin=projected.PIN,admits=projected.accepts)
            projected.compare(layout,archived,trial)
            for key,batch in ledgers.items():
                for method in prior.MODES:
                    require(projected.same_visit(batch[method],archived[3][key][method]),key)
        for (_,i,_),batch in ledgers.items():
            if projected.accepts(layout,queries[i],"paid",head["subjects"]):
                for a,b in (("tree","paid"),("tree-quarter","quarter")):
                    require(batch[a] == batch[b] | dict(mode=a),batch[a])
        results[layout] = trial
    a,b = results.values()
    require(a[2] == b[2] and a[3].keys() == b[3].keys(), graph)
    require({k:v for k,v in a[0].items() if k != "builder"} ==
            {k:v for k,v in b[0].items() if k != "builder"}, graph)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph",choices=(*prior.GRAPHS,*EXTRA))
    for label in ("output","data","stream","flat","driver"):
        parser.add_argument("--"+label,type=Path)
    args = parser.parse_args()
    if args.output and not all((args.data,args.stream,args.flat,args.driver)):
        parser.error("replay needs input data and three workers")
    for graph in (args.graph,) if args.graph else (*prior.GRAPHS,*EXTRA):
        if args.output:
            rows = fixture(graph,args.data)
            for layout in ("flat","stream"):
                folder = args.output/layout
                folder.mkdir(parents=True,exist_ok=True)
                job = argparse.Namespace(data=args.data,builder=getattr(args,layout),
                                         driver=args.driver,output=folder)
                prior.record(graph,job,pin=PIN,flat=layout=="flat",run="proof-tree",
                             rows=rows,requests=requests)
        results = audit(graph,args.output or ARCHIVE,args.data)
        for layout,(_,_,queries,visits) in results.items():
            n = queries[0]["length"]
            row = visits["plain",0,n]
            print(graph,layout,n,[row[m]["reads"] for m in METHODS])


if __name__ == "__main__":
    main()
