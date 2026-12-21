"""Run one synthetic streaming query per process in opposite orders."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from .reuse import COLUMNS, forecast

RESULT = ("status", "rows", "calls", "requested", "resizes", "peak",
          "spill", "materialized", "correct", "clean", "valid")
HEADER = ("order", *COLUMNS[:5], *RESULT, "exit")


def schedule():
    cases = list(forecast())
    for order, sequence in (("forward", cases), ("reverse", reversed(cases))):
        for cell in sequence:
            yield order, tuple(map(str, cell[:5]))


def attempt(worker, key, env):
    try:
        run = subprocess.run([worker, *key], env=env, text=True, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return ("timeout", *([-1] * (len(RESULT)-1)), 124)
    values = run.stdout.rstrip("\n").split("\t")
    if run.stderr:
        print(key, run.stderr, file=sys.stderr)
    if tuple(values[:5]) != key or len(values) != len(HEADER)-2 or "\n" in "".join(values):
        print(key, repr(run.stdout), file=sys.stderr)
        return ("malformed", *([-1] * (len(RESULT)-1)), run.returncode)
    return (*values[5:], run.returncode)


def capture(worker):
    if not worker.is_file() or not os.access(worker, os.X_OK):
        raise ValueError("expected the compiled spill_alloc example")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env["RAYON_NUM_THREADS"] = "1"
    print(*HEADER, sep="\t", flush=True)
    failed = False
    for order, key in schedule():
        result = attempt(worker, key, env)
        print(order, *key, *result, sep="\t", flush=True)
        failed |= result[0] != "ok" or result[-1] != 0
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    raise SystemExit(capture(parser.parse_args().worker.resolve()))
