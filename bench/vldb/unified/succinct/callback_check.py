"""A88. Same machines and images as the retained group payment controls."""
import argparse
from pathlib import Path

from evidence import RESULTS, require
from packet_check import OUT as PACKETS, PIN as PACKED
from report_check import SHAPES, audit as reference, record
from role_check import OUT as BASE, PIN as RECURSIVE, images

PIN = "47f372197b289bdb02629f87c835b3c6b06c07eb"
OUT = RESULTS / "callback-a88"
PATHS = {"off": (BASE / "table", RECURSIVE),
         "sweep": (PACKETS / "sweep", PACKED),
         "priced": (PACKETS / "priced", PACKED)}


def verify(row, old):
    receipt = {k:v for k,v in row.items() if k != "events"}
    if row["buy"] in ("off","eager"):
        require(receipt == old, (row,old))
        return
    q, paid, rent, largest, peak, held, n, used, delivered, denied, pending, billed = row["offer"]
    require(row["roles"] == old["roles"], (row,old))
    require([q,peak,held,n] == [old["offer"][0],*old["offer"][4:7]], (row,old))
    require(not denied and not old["offer"][9], (row,old))
    calls, accepted, skip, group = row["events"]
    require(rent <= old["offer"][2], (row,old))
    require(largest <= group <= old["offer"][3], (row,old))
    require(not old["offer"][7] or used, (row,old))
    if not skip:
        receipt["offer"] = [*row["offer"][:3],group,*row["offer"][4:]]
        require(receipt == old, (row,old))
    else:
        require(billed < row["groups"] and skip <= accepted <= row["rows"], row)
        require(calls == accepted, row)
        require(used and not denied, row)


def audit(graph, folder, data=None):
    variants = {}
    for mode, (prior,pin) in PATHS.items():
        packet = None if mode=="off" else mode
        expected = reference(graph,prior,data,pin=pin,role="table",packet=packet)
        source = folder / mode
        require(images(source,graph) == images(prior,graph), (graph,mode))
        rows = reference(graph,source,data,pin=PIN,role="table",packet=packet,checkpoint="callback")
        require(rows.keys() == expected.keys(), (graph,mode))
        for key, batch in rows.items():
            for arm, row in batch.items():
                verify(row, expected[key][arm])
        variants[mode] = expected, rows
    return variants


def summarize(graph, variants):
    print(graph, 12*len(variants["off"][0]), "new visits")
    for mode, (group,callback) in variants.items():
        for arm in ("match","quarter"):
            scores = [0]*3
            changes = [0]*3
            worst = (1,None)
            for key, batch in callback.items():
                if key[-1] != "refund":continue
                row = batch[arm]
                old = group[key][arm]
                a,b = old["reads"],row["reads"]
                scores[1+(b>a)-(b<a)] += 1
                changes[0] += int(row["events"][2]>0)
                changes[1] += int(row["offer"][7]>0 and old["offer"][7]==0)
                changes[2] += int(row["offer"][7]>0 and row["offer"][8]==0)
                if a and b/a>worst[0]:worst=(b/a,key)
            print(graph,mode,arm,scores,changes,worst)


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
                record(graph, job, pin=PIN, role="table", packet=packet, checkpoint="callback")
        summarize(graph, audit(graph, args.output or OUT, args.data))
