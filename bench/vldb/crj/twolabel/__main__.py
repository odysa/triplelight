"""Reconstruct one or two exterior labels and verify full implicit products."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from ..oracle.graph import Graph, LimitExceeded
from .replay import assess


def report(graph_path, source, factors, *, matching=False):
    raw = graph_path.read_bytes()
    obj = json.loads(raw)
    graph = Graph(obj["nodes"], obj["edges"], obj.get("predicate_known", True))
    inputs = source.read_bytes()
    records = inputs.splitlines()
    raw_factors = factors.read_bytes()
    fixtures = raw_factors.splitlines()
    if not records or len(records) != len(fixtures):
        raise ValueError("expected one factor record per trace and at least one trace")
    rows, skipped = [], []
    for i, (trace, fixture) in enumerate(zip(records, fixtures)):
        try:
            rows.append(assess(graph, json.loads(trace), json.loads(fixture), i, matching=matching))
        except LimitExceeded as exc:
            skipped.append(dict(batch=i, reason=str(exc)))
        except (ArithmeticError, ValueError) as exc:
            raise ValueError(f"batch {i}: {exc}") from None
    return dict(version=1, mode="replay", graph_sha256=hashlib.sha256(raw).hexdigest(),
                input_sha256=hashlib.sha256(inputs).hexdigest(), batches=len(records),
                verified=len(rows), skipped=skipped, metrics=rows, row_kind="factor_occurrences",
                factors_sha256=hashlib.sha256(raw_factors).hexdigest(),
                oracle_verified=sum(r["opt"] is not None for r in rows), require_matching=matching)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["replay"])
    parser.add_argument("graph", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--factors", type=Path, required=True)
    parser.add_argument("--matching", action="store_true", help="require a zipped matching of non-free pairs first")
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.revision and not re.fullmatch("[0-9a-f]{40}", args.revision):
        parser.error("supply the full commit ID")
    try:
        result = report(args.graph, args.source, args.factors, matching=args.matching)
        if args.binary:
            result["binary_sha256"] = hashlib.sha256(args.binary.read_bytes()).hexdigest()
        if args.revision:
            result["revision"] = args.revision
    except (KeyError, TypeError, UnicodeError, OSError):
        parser.error("invalid or unreadable graph, batch, trace or binary")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
