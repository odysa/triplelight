"""Capture or verify six switches using the existing typed RDF product harness."""
import argparse
from functools import partial
import gzip
import json
from pathlib import Path

from . import parity
from .. import product_receipts, product_trial
from audit_pack import parse, require, same

HERE = product_receipts.OUT / "shared"
REFERENCE = product_receipts.OUT / "after.json.gz"


def verify(receipt, *, pin=True, bind_first=False):
    if pin:
        previous = parse(gzip.decompress(REFERENCE.read_bytes()))
        require(same(previous["binaries"], receipt["binaries"]), "unexpected build")
    return product_receipts.summary("after", receipt, suites=partial(parity.suites, bind_first=bind_first))


def capture(native, tool, work, result, *, bind_first=False):
    require(not result.exists(), "capture already present")
    report = product_trial.run(native, tool, work, None, suites=partial(parity.suites, bind_first=bind_first))
    data = json.dumps(report, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    with result.open("xb") as stream:
        stream.write(gzip.compress(data, mtime=0))
    return verify(report, pin=False, bind_first=bind_first)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--capture", type=Path, nargs=4, metavar=("NATIVE", "TOOL", "WORK", "RESULT"))
    cli.add_argument("--bind-first", action="store_true")
    args = cli.parse_args()
    if args.capture:
        outcome = capture(*args.capture, bind_first=args.bind_first)
    else:
        filename = "bind-first.json.gz" if args.bind_first else "parity.json.gz"
        outcome = verify(parse(gzip.decompress((HERE / filename).read_bytes())), bind_first=args.bind_first)
    print(json.dumps(outcome, sort_keys=True, indent=2))
