"""Check registered CRJ private evidence offline and emit aggregate identification intervals."""

import argparse
import json
from pathlib import Path

from ..capture import POLICIES
from .audit import audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arm in POLICIES:
        parser.add_argument("--" + arm, nargs=2, type=Path, metavar=("FOLDER", "PRIVATE_TAPE"))
    parser.add_argument("--pool-source", type=Path, help="allow offline pooling by predicate, requires Queries/")
    args = parser.parse_args()
    inputs = {a: getattr(args, a) for a in POLICIES if getattr(args, a)}
    if not inputs:
        parser.error("supply at least one --paired or --meeting folder and tape")
    try:
        report = audit(inputs, args.pool_source)
    except Exception:
        # Parser exceptions, paths and hard-to-validate input strings can
        # disclose private tape content. No partial results or exception text.
        parser.exit(1, "Verification failed. No private diagnostics emitted.\n")
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
