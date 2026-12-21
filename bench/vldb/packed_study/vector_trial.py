#!/usr/bin/env python3
"""Emit the same physical POS files with scalar and vectored writers."""
import argparse
from pathlib import Path

from output_trial import VECTORS, trial

REVISION = "0e133bcf391f165958ee90e0fb6301ec2190df79"
VERSION = "pos-vector-v1"
MODES = ("auto", "pool", *VECTORS)


def run(args):
    trial(args, pin=REVISION, version=VERSION, modes=MODES, copies=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "stores", "scratch", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
