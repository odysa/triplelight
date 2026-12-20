"""Untimed independent replay. Only public aggregate counters and digests are emitted."""
import argparse
import json
from pathlib import Path

from ..prefixes.flow import Checked
from .model import Prices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cases = parser.add_subparsers(dest="command", required=True)
    wd = cases.add_parser("wdbench")
    for name in ("source", "store", "reader", "original", "expanded"):
        wd.add_argument(name, type=Path)
    wd.add_argument("--group", choices=("original", "expanded", "both"), default="both")
    wd.add_argument("--policy", choices=("paired", "meeting", "both"), default="both")
    comparative = wd.add_mutually_exclusive_group()
    comparative.add_argument("--balanced", action="store_true", help="bid by opened endpoint counts")
    comparative.add_argument("--closure", action="store_true", help="certify negatives after the balanced replay")
    synth = cases.add_parser("synthetic")
    synth.add_argument("split", choices=("tiny", "train", "held"))
    private = cases.add_parser("replay")
    private.add_argument("graph", type=Path)
    private.add_argument("trace", type=Path)
    private.add_argument("--manifest", type=Path)
    for cmd in (wd, synth, private):
        cmd.add_argument("--flow", type=Path, help="optional existing prefix-flow executable")
    for cmd in (wd, synth):
        cmd.add_argument("--alpha", type=int, choices=(1, 4, 16), help="cost per posting in addition to each delivery")
    args = parser.parse_args()
    if args.command != "replay":
        args.prices = Prices(alpha=args.alpha, beta=1) if args.alpha else Prices()
    solver = Checked(args.flow.resolve(strict=True)) if args.flow else None
    if args.command == "wdbench":
        from .wdbench import wdbench
        if (args.balanced or args.closure) and args.alpha:
            parser.error("adaptive replay does not take a fixed price")
        if args.closure:
            from .negative import replay
            rows = wdbench(args, solver, evaluate=replay)
        elif args.balanced:
            if args.flow:
                parser.error("balanced replay reuses prior optima and has no flow backend")
            from .balanced import replay
            rows = wdbench(args, None, evaluate=replay)
        else:
            rows = wdbench(args, solver)
    else:
        from .synthetic import fixtures, synthetic
        rows = synthetic(args, solver) if args.command == "synthetic" else fixtures(args, solver)
    for row in rows:
        print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
