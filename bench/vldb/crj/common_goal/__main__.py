"""Reproduce the common-goal posting oracle checks from the repository root."""

import argparse
from dataclasses import asdict
import json
import sys

from . import evaluate
from .exhaustive import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--vertices", type=int, choices=(1, 2, 3), default=2,
                        help="exhaust all labelled graphs of this size (default 2)")
    source.add_argument("--stdin", action="store_true", help="read one JSON batch from stdin")
    args = parser.parse_args()
    if args.stdin:
        try:
            result = evaluate(**json.load(sys.stdin))
        except (TypeError, ValueError) as exc:
            parser.error(str(exc))
        report = asdict(result)
        for mode in ("paired", "funded", "balanced", "product", "capped_product", "streaming_product"):
            work = getattr(result, mode)
            if work is not None:
                report[mode].update(events=work.events, distinct=work.distinct)
    else:
        report = verify(args.vertices)
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
