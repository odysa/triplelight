#!/usr/bin/env python3
"""Revisit all prior POS output arms, then balance the three vector policies over six runs."""
import argparse
from itertools import permutations
from pathlib import Path

from output_trial import EXTENTS, VECTORS, trial
from stream_certificate import require

REVISION = "1982b6354efd2da7bc51def29515bc2103e82898"
VERSION = "pos-dyadic-v1"
MODES = ("auto", "pool", *VECTORS, *EXTENTS)
TIMED = ("preserve", "dyadic", "deferred")


def panels():
    yield "controls", MODES
    for i, order in enumerate(permutations(TIMED), 1):
        yield f"balanced-{i}", order


def run(args):
    stores = args.stores.resolve(strict=True)
    require(not args.scratch.resolve().is_relative_to(stores)
            and not args.output.resolve().is_relative_to(stores), "output in physical controls")
    args.scratch.mkdir()
    args.output.mkdir()
    failures = []
    for name, modes in panels():
        panel = argparse.Namespace(release=args.release, stores=stores,
                                   scratch=args.scratch / name, output=args.output / (name+".jsonl.gz"))
        try:
            trial(panel, pin=REVISION, version=VERSION, modes=modes, copies=True, timing=True)
        except Exception as error:
            failures.append((name, str(error)))
    require(not failures, f"failed vector panels: {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "stores", "scratch", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
