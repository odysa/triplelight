#!/usr/bin/env python3
"""Replay four bounded POS writers on the same immutable controls."""
import argparse
from pathlib import Path

from output_trial import trial

REVISION = "5bbc08b51a74e0fcd2e54b88513fecea255c1c2e"
VERSION = "pos-pool-v1"
MODES = ("off", "auto", "pool", "mixed")


def run(args):
    trial(args, pin=REVISION, version=VERSION, modes=MODES, copies=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "stores", "scratch", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
