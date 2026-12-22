"""Verify the one-start construction supplement and emit its deterministic report."""

from argparse import ArgumentParser
import json
from pathlib import Path

from .archive import RELEASE
from .audit import report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, default=RELEASE / "receipts.json.gz")
    print(json.dumps(report(parser.parse_args().packet), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
