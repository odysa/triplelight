"""Compare endpoint masks to intrusive and cached chains using immutable images."""
import argparse
import json
from pathlib import Path

import chains_check as model
import sweep_panel as scans


def replay(path):
    return scans.replay(path,model)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger",type=Path)
    cli.add_argument("--replay",action="store_true")
    cli.add_argument("--input",type=Path)
    cli.add_argument("--binary",type=Path)
    cli.add_argument("--case",choices=model.CASES)
    cli.add_argument("--layout",choices=scans.LAYOUTS,default="anchors")
    cli.add_argument("--budget",type=int,choices=model.BUDGETS,default=scans.BYTES)
    cli.add_argument("--reserve-gib",type=int,default=15)
    cli.add_argument("--deadline",type=float,default=180)
    args=cli.parse_args()
    if not args.replay:
        if not all([args.input,args.binary,args.case]) or args.deadline<=0 or args.reserve_gib<0:
            cli.error("need input, binary, case and valid limits")
        scans.capture(args,model)
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
