#!/usr/bin/env python3
"""Run a matched physical-layout and compressed-kernel campaign."""
import argparse
from pathlib import Path

import gap_plan
from compare import compare
from plan import LIMITS
from progress_trial import diagnose


def diagnostic(args, release, query, arm, texts, answers, emit):
    diagnose(args, release, query, arm, texts, answers, emit, sequence=((0, query), (1, query)))


def trial(args):
    compare(args, gap_plan, diagnostic)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("main", "candidate", "work", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("main_sha")
    parser.add_argument("candidate_sha")
    parser.add_argument("--no-evict", action="store_false", dest="evict", help="uncontrolled OS pages")
    parser.set_defaults(**LIMITS)
    trial(parser.parse_args())
