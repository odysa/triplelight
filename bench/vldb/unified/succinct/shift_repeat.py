"""A58R repeats the original exchange doses on the exact A53 regular source."""

import argparse
import json
from pathlib import Path

from evidence import RESULTS, require
from shift_packets import DOSES, RUNS
from shift_panel import audit, record
from shift_regular import REGULAR, generate

OUT = RESULTS / "shift-a58r"


def check(graph,folder,replay=False):
    with (folder/f"{graph}.jsonl").open() as fp:
        header=json.loads(next(fp))
    dose=DOSES[RUNS.index(graph)]
    edit=header["edit"]
    require(edit["regular"]==REGULAR and (header["source"]==REGULAR)==(dose==0),graph)
    require(len(bytes.fromhex(edit["left_owners"]))==32,graph)
    return audit(graph,folder,replay,generator=generate)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("output","builder","driver","sweep"):
        parser.add_argument("--"+name,type=Path)
    parser.add_argument("--graph",choices=RUNS)
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    if args.output or args.builder or args.driver or args.sweep:
        if not all((args.output,args.builder,args.driver,args.sweep)):
            parser.error("recording needs --output --builder --driver --sweep")
        args.output.mkdir(exist_ok=True)
    for graph in (args.graph,) if args.graph else RUNS:
        if args.output:
            record(graph,None,args.output,args.builder,args.driver,args.sweep,generator=generate)
        check(graph,args.output or OUT,args.replay)
