"""Solve a four-part typed support and save a new integer certificate."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from optimize import solve
from support import Support
from verify import identify, read, require, verify


def run(rows, h, method="accelerated", full=False):
    require(type(h) is int and h >= 1, "positive h")
    digest = identify(rows)
    proof = solve(Support(rows), h, method, full)
    proof["support"] = digest
    verify(rows, proof, h)
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path)
    parser.add_argument("h", type=int)
    parser.add_argument("proof", type=Path)
    parser.add_argument("--method", default="accelerated",
                        choices=("accelerated", "shifted", "zero", "trim"))
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    result = run(read(args.graph), args.h, args.method, args.full)
    with args.proof.open("x", encoding="ascii") as out:
        out.write(json.dumps(result, sort_keys=True, separators=(",", ":"))+"\n")
    print("score", result["score"], "lower", sum(result["charge"]), "/", result["scale"],
          "rounds", result["rounds"], "/", result["cap"])
