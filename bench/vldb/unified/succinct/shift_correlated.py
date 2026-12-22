"""A58 diagnostic re-audit. Keep the registered failure and check the answers separately."""

import argparse
import json
from pathlib import Path

from evidence import DUMPS, RESULTS, require
from lanes_panel import check_probes
from shift_panel import GRAPHS, audit, check_packet, jobs, modes, verify_build
from shift_packets import RUNS
from shift_regular import REGULAR

OUT = RESULTS / "shift-a58-correlated"


def expected_failure(graph,folder):
    try:
        audit(graph,folder)
    except ValueError as exc:
        first=exc.args[0]
        require(isinstance(first,dict),exc)
        if graph==RUNS[0]:
            require(first.get("sha256")=="0a6ef19ba53c8973c29317012627d9a766585253f3d5051a1d9e2c88da2277ff",first)
            return "source drift"
        require(first.get("order")=="2" and first.get("slot")=="2" and first.get("sorted")=="0",first)
        return "zero-sort PSO"
    raise ValueError(("expected archived registration failure",graph))


def scan(record,index,label,mode,proof,signatures):
    require((record["slot"],record["label"],record["mode"])==(index,label,mode),record)
    require(record["exit"]==0 and not record["stderr"],record)
    require(all(record[key]>0 for key in ("cpu_s","wall_ns","rss")),record)
    # This is an answer and work audit only. All arms produced
    # the same image, so require identical counters across labels.
    for slot,row in zip(range(6),record["rows"],strict=True):
        answer=proof[slot]
        require(int(row["slot"])==int(row["order"])==slot,row)
        require(int(row["rows"])==int(row["decoded"])==answer["rows"],row)
        require(int(row["fold"])==answer["fold"] and int(row["ns"])>0,row)
        require(row["sha256"]==(answer["sha256"] if mode=="proof" else ""),row)
        work=tuple(int(row[k]) for k in ("read_bytes","buffered","sorted"))
        require(signatures.setdefault(slot,work)==work,row)
        require(work[0]>0 and work[1]>0 and work[2]>=0,row)
        require((work[2]==0)==(slot==2),row)


def check(graph,folder,replay=False):
    if graph in DUMPS:
        return audit(graph,folder)
    reason=expected_failure(graph,folder)
    with (folder/f"{graph}.jsonl").open() as fp:
        header=json.loads(next(fp))
        require(header["graph"]==graph and header["source"]!=REGULAR,graph)
        packet,proof=check_packet(graph,folder,header,replay)
        baseline=None
        all_costs=None
        signatures={}
        for index,label,env in jobs(graph):
            build=json.loads(next(fp))
            require((build["slot"],build["label"],build["env"])==(index,label,env),build)
            baseline=verify_build(build,baseline)
            if index==1:
                change=json.loads(next(fp))
                require(change==dict(reason="outside",saved=0),change)
            costs={}
            check_probes(folder/f"{graph}-{index}.csv",packet,json.loads(next(fp)),signatures=costs)
            if all_costs is not None:
                require(all_costs==costs,graph)
            all_costs=costs
            for mode in modes(index):
                scan(json.loads(next(fp)),index,label,mode,proof,signatures)
        require(next(fp,None) is None,graph)
    print(graph,reason,"equal-image negative",baseline["image"],"B",len(packet),"queries")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder",type=Path,default=OUT)
    parser.add_argument("--graph",choices=GRAPHS)
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    for name in (args.graph,) if args.graph else GRAPHS:
        check(name,args.folder,args.replay)
