"""Read an original role campaign or verify the digest of every archived panel."""

import argparse
from itertools import product
from pathlib import Path

from . import role_panels
from .role_costs import require
from .role_prices import digest


def load(root, source, binary, methods, orders, labels, manifest=None):
    if (root / "index.json").is_file():
        require(manifest is not None, "pass the published campaign index SHA-256 via --manifest")
        names = {f"{tag}/{order}/{label}" for tag, order, label in product(methods, orders, labels)}
        return role_panels.load(root, manifest, names)
    require(manifest is None and (root / "source").read_text().strip() == source
            and digest((root / "launch").read_bytes()) == binary, "campaign provenance")
    return root


def options(description, extend=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("results", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--manifest", help="SHA-256 of the archived campaign's index.json")
    parser.add_argument("--partial", action="store_true", help="inspect an unfinished live run")
    parser.add_argument("--stress", type=Path, nargs=2, metavar=("RESULTS", "INPUTS"))
    if extend:
        extend(parser)
    args = parser.parse_args()
    require(not (args.manifest and args.partial), "an archive must be complete")
    return args
