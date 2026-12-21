"""Replay the 64 MiB panel separately, placing Park before Mixed."""

import argparse
from pathlib import Path

from contact_demo import require
from contact_memory import capture, packed
from contact_park import REVERSED, verify
from contact_rent_yago import archive, read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("release", type=Path)
    parser.add_argument("inputs", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    original = read(root / "degree-64.json.gz")
    verify(original, 64)
    destination = root / "repeat-64.json.gz"
    private = root / "repeat-64"
    require(not destination.exists(), "already repeated")
    capture(args.release.resolve(), args.inputs.resolve(), private, 64, panel=REVERSED)
    data = packed(private, panel=REVERSED)
    archive(data, destination)
    require(data["meta"] == original["meta"], "unmatched controls")
    print("repeat-64", verify(read(destination), 64, panel=REVERSED))


if __name__ == "__main__":
    main()
