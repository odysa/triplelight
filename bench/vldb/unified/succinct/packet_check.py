"""A87. Reconcile level-wise packet inverses and their transient permutations."""
import argparse
from pathlib import Path

from role_check import OUT as BASE, PIN as REFERENCE, images
from evidence import RESULTS, require
from report_check import SHAPES, audit as reference, record

PIN = "5e7c95c92636535d4cb34ccc9291bb6403b970ff"
OUT = RESULTS / "packet-a87"
POLICIES = ("held", "sweep", "priced")


def verify(row, base, policy):
    t = row["trace"]
    require(t[15] <= t[13] and t[19] <= min(65536, t[16]), row)
    require(t[17] <= t[16] <= 2 * t[18] and t[17] <= t[18] <= row["rows"], row)
    require(t[23] <= t[24] and t[25] <= t[21], row)
    require(t[14] + t[23] <= t[21] // 4 + t[25], row)
    require(t[14] + t[23] <= row["reads"], row)
    require(row["roles"] == base["roles"], row)
    require(row["offer"][0] == base["offer"][0], row)
    require(row["offer"][4:7] == base["offer"][4:7], row)
    require(row["sorted"] == base["sorted"] + (0 if policy == "held" else t[16]), row)
    if row["window"] == "off" or row["buy"] == "eager" or row["limit"] <= 64:
        require(row == base, (row, base))


def audit(graph, folder, data=None):
    prior = BASE / "table"
    expected = images(prior, graph)
    variants = {"off": reference(graph,prior,data,pin=REFERENCE,role="table")}
    for policy in POLICIES:
        source = folder / policy
        require(images(source, graph) == expected, (graph, policy))
        rows = reference(graph,source,data,pin=PIN,role="table",packet=policy)
        require(rows.keys() == variants["off"].keys(), (graph, policy))
        for key, batch in rows.items():
            for arm, row in batch.items():
                verify(row, variants["off"][key][arm], policy)
        variants[policy] = rows
    return variants


def summarize(graph, variants):
    print(graph, 12 * len(variants["off"]), "new visits")
    for mode in ("off","compose","moved"):
        for order in ("spo","pso"):
            k = max((x for x in variants["off"] if x[:3]==(mode,order,None) and x[-1]=="refund"),
                    key=lambda x:x[3])
            for arm in ("off","match"):
                rows = [v[k][arm] for v in variants.values()]
                print(graph,mode,order,arm,[r["reads"] for r in rows],
                      [r["trace"][23] for r in rows],rows[-1]["trace"][16:20])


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
            for policy in POLICIES:
                job = argparse.Namespace(**vars(args))
                job.output = args.output / policy
                job.output.mkdir(exist_ok=True)
                record(graph, job, pin=PIN, role="table", packet=policy)
        summarize(graph, audit(graph, args.output or OUT, args.data))
