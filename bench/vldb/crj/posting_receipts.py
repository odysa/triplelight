"""Pack and check deterministic, redacted posting experiment receipts."""
import argparse
import gzip
from pathlib import Path
import sys

from corpus_deferred import digest, encoded, fields, parse, require, same, sha


def read(path, expected=None):
    raw = gzip.decompress(path.read_bytes())
    require(expected is None or digest(raw) == expected, "prior ledger drift")
    receipt = parse(raw)
    require(encoded(receipt) == raw, "noncanonical projection")
    return receipt


def checked_runs(receipt, settings, groups, binaries):
    fields(receipt, ("settings", "original", "binary_sha256", "runs"))
    original = receipt["original"]
    require(type(original) is bool and same(receipt["settings"], settings), "protocol changed")
    workers, runs = receipt["binary_sha256"], receipt["runs"]
    require(workers.keys() == runs.keys() == groups.keys() and all(map(sha, workers.values()))
            and (not original or workers == binaries), "worker binding")
    issued = set()
    for label, arms in groups.items():
        require(list(runs[label]) == list(arms), "missing or reordered arm")
        for arm in arms:
            data = runs[label][arm]
            fields(data, ("attempts_sha256", "dispatch_sha256", "rows"))
            for name in ("attempts_sha256", "dispatch_sha256"):
                h = data[name]
                require(sha(h) and h not in issued, "missing or reused receipt")
                issued.add(h)
    return runs


def cli(description, capture, report):
    parser = argparse.ArgumentParser(description=description)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("pack", "capture"):
        p = commands.add_parser(name)
        for flag in ("source", "store", "workers", "private"):
            p.add_argument("--" + flag, type=Path, required=True)
        p.add_argument("ledger", type=Path)
    p = commands.add_parser("report")
    p.add_argument("ledger", type=Path)
    p.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.command != "report":
        require(not args.ledger.exists(), "choose a new ledger")
        receipt = capture(args)
        report(receipt)
        with args.ledger.open("xb") as out:
            out.write(gzip.compress(encoded(receipt), mtime=0))
        return
    receipt = read(args.ledger)
    result = encoded(report(receipt))
    if args.verify:
        require(args.verify.read_bytes() == result, "posting report drift")
    else:
        sys.stdout.buffer.write(result)
