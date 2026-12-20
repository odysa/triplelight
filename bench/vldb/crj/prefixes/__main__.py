"""Capture private traces or replay them against an immutable disk snapshot."""

import argparse
import os
from pathlib import Path

from .capture import BUILDS, capture


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["capture", "solve"])
    parser.add_argument("build", choices=BUILDS)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("binary", type=Path, help="wdbench-ids to capture or crj_prefix to solve")
    parser.add_argument("private", type=Path, help="private trace directory")
    parser.add_argument("--flow", type=Path, help="optional checked flow solver")
    args = parser.parse_args()
    args.binary = args.binary.resolve(strict=True)
    args.private = args.private.resolve()
    args.store = args.store.resolve(strict=True)
    if args.command == "capture":
        capture(args)
    else:
        from .measure import solve

        solve(args)


if __name__ == "__main__":
    main()
