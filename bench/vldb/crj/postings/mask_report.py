"""Replay exact per-operand predictions and check proof-order and memory invariants."""
import argparse
import json
from pathlib import Path

from . import chunk_report, mask_model
from .mask_capture import CASES, DIRECTORY, POLICIES, REVISION


def prediction(weights, arm):
    if arm in mask_model.ARMS:
        return mask_model.policy(weights, arm)
    return chunk_report.prediction(weights, arm)


PANEL = chunk_report.Panel(REVISION, CASES, POLICIES, prediction, (
    ("certified", "mask-certified"), ("mask-price", "mask-certified"),
    ("mask-certified", "mask-prefix"), ("mask-prefix", "mask-budget"),
    ("mask-budget", "mask-interleave"), ("mask-prefix", "mask-eager"),
    ("bitmap", "mask-eager"),
))


def verify(header, records):
    return chunk_report.verify(header, records, PANEL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="?", default=DIRECTORY / "runs.jsonl")
    args = parser.parse_args()
    header, *records = chunk_report.audit.lines(args.runs)
    print(json.dumps(verify(header, records), sort_keys=True, indent=2))
