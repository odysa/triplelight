"""Regenerate the secondary report using only the hash-pinned public packet."""

from argparse import ArgumentParser
import json
from pathlib import Path

from .report import replay

DEFAULT = Path(__file__).resolve().parents[3] / "results/unified-flow-01"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DEFAULT)
    args = parser.parse_args()
    print(json.dumps(replay(args.folder), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
