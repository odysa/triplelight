"""Replay the public arithmetic or check one specified custodial archive with additional inputs."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from exhaustive import counts
from peeling import require
from report import check, encode, exact, parse, prior, sha

HERE = Path(__file__).resolve().parent
RECORD = "a0f2a4d1f8660898ad82a5e93903009f67c526a7deb6e50332a834103119ab86"
FILES = {"README.md", "exhaustive.py", "model.json", "peeling.py", "record.json",
         "replay.py", "report.py", "test_peeling.py", "test_replay.py", "verify.py"}


def public():
    checksum = "".join(f"{sha(exact(HERE / name))}  {name}\n" for name in sorted(FILES))
    require(checksum.encode("ascii") == exact(HERE / "SHA256SUMS"), "package inventory")
    exercise = parse(exact(HERE / "model.json"))
    require(encode(exercise) == encode(counts()), "small-model results")
    result = parse(exact(HERE / "record.json", pin=RECORD))
    check(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="prior reference packet, default sibling if present")
    parser.add_argument("--panel", type=Path, help="restricted reference panel")
    parser.add_argument("--kit", type=Path, help="also check the restricted producer source tree")
    parser.add_argument("--capture", type=Path, help="restricted peeling and ARQ capture")
    parser.add_argument("--receipt", help="custodian's independently recorded SHA-256 of the capture receipt")
    args = parser.parse_args()
    supplied = [x is not None for x in (args.panel, args.capture, args.receipt)]
    if (args.kit is not None or any(supplied)) and not all(supplied):
        parser.error("provide --panel, --capture and --receipt together")
    result = public()
    source = args.source or HERE.parent / "source"
    if args.source is not None or any(supplied) or source.exists():
        prior(source)
        print("Prior cardinalities and joint commitment agree.")
    print("Verified 327680 small graph assignments and public reduction arithmetic.")
    if all(supplied):
        from replay import reduce
        observed = reduce(args.capture, args.panel, args.receipt, source, args.kit)
        require(encode(observed) == encode(result), "archive reduction mismatch")
        print("All four retained graphs, ledgers, answers and independent traversals agree.")
    else:
        print("Private graphs and responses were not provided.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print a path, identifier or term from a restricted capture.
        raise SystemExit("Replay failed (" + type(error).__name__ + ").") from None
