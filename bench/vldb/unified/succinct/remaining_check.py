"""A89. Reconcile bounded PS suffix reporting with the full callback purchase."""
import argparse
from pathlib import Path

from callback_check import OUT as PRIOR, PIN as PREVIOUS
from evidence import RESULTS, require
from report_check import SHAPES, audit as reference, record
from role_check import images

PIN = "df2bb6dfb99575da9a615fd604bbb68f1e604ac0"
OUT = RESULTS / "remaining-a89"
PATHS = ("off","sweep","priced")


def verify(row, old, unsigned_pso):
    state, first, end, maximum, k, upper, floor, peak, kept = row["range"]
    if not state:
        require({i:j for i,j in row.items() if i!="range"} == old, (row,old))
        return
    require(unsigned_pso and row["buy"] in ("match","quarter"), row)
    require(row["reads"] <= old["reads"], (row,old))
    a,b = row["offer"],old["offer"]
    require(b[7]>0 and b[1]>=a[1], (row,old))
    require(row["reads"]-a[1] == old["reads"]-b[1], (row,old))
    require(row["roles"]==old["roles"], row)
    x,y = row["trace"],old["trace"]
    require(x[:7]==y[:7] and x[7]<=y[7] and x[8:]==y[8:], (row,old))
    if state==1:
        require(a[:1]+a[2:]==b[:1]+b[2:], (row,old))
        require(row["events"]==old["events"], row)
        require(a[1]<=upper<=floor<=b[1], (row,old))
        require(first<end and end-first<=k<=maximum<a[6],row)
        require(row["sorted"]==old["sorted"]+k, row)
        require(kept==4*k<=b[5] and 8*k<=peak<=b[4],row)
    else:
        require(state==2 and not a[7] and b[8]==0,row)
        require(b[7]==1 and row["sorted"]==old["sorted"],row)


def audit(graph, folder, data=None):
    variants = {}
    for mode in PATHS:
        packet = None if mode=="off" else mode
        old = reference(graph,PRIOR/mode,data,pin=PREVIOUS,role="table",
                        packet=packet,checkpoint="callback")
        source = folder / mode
        require(images(source,graph)==images(PRIOR/mode,graph), (graph,mode))
        rows = reference(graph,source,data,pin=PIN,role="table",packet=packet,checkpoint="remaining")
        require(rows.keys()==old.keys(), (graph,mode))
        for key, batch in rows.items():
            for arm,row in batch.items():
                verify(row, old[key][arm], key[0]!="moved" and key[1]=="pso")
        variants[mode] = old,rows
    return variants


def summarize(graph, variants):
    print(graph, 12*len(variants["off"][0]), "new visits")
    for mode, (old,new) in variants.items():
        for arm in ("match","quarter"):
            states = [0]*3
            best = (1,None)
            for key, batch in new.items():
                row = batch[arm]
                states[row["range"][0]] += 1
                a,b = old[key][arm]["reads"],row["reads"]
                if a and b/a<best[0]:best=(b/a,key)
            print(graph,mode,arm,states,best)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph",choices=SHAPES)
    for k in ("data","output","unsigned","moved","driver"):
        parser.add_argument("--"+k,type=Path)
    args = parser.parse_args()
    if args.output:
        if not all((args.data,args.unsigned,args.moved,args.driver)):
            parser.error("missing workers")
        args.output.mkdir(exist_ok=True)
    for graph in (args.graph,) if args.graph else SHAPES:
        if args.output:
            for mode in PATHS:
                job = argparse.Namespace(**vars(args))
                job.output = args.output / mode
                job.output.mkdir(exist_ok=True)
                packet = None if mode=="off" else mode
                record(graph, job, pin=PIN, role="table", packet=packet, checkpoint="remaining")
        summarize(graph, audit(graph, args.output or OUT, args.data))
