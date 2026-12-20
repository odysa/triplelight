"""Check private bounded CRJ traces. Publish only aggregate metrics and input hashes."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from ..oracle.graph import Graph, LimitExceeded
from .replay import assess


def report(graph, trace, factors):
    files = dict(graph=graph.read_bytes(), trace=trace.read_bytes(), factors=factors.read_bytes())
    data = json.loads(files["graph"])
    g = Graph(data["nodes"], data["edges"], data.get("predicate_known", True))
    records, fixtures = files["trace"].splitlines(), files["factors"].splitlines()
    if not records or len(records) != len(fixtures):
        raise ValueError("expected one independent fixture per trace")
    verified, skipped = [], []
    for index, (line, fixture) in enumerate(zip(records, fixtures)):
        try:
            verified.append(assess(g, json.loads(line), json.loads(fixture), index))
        except LimitExceeded as exc:
            skipped.append(dict(batch=index, reason=str(exc)))
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"batch {index} failed because {exc}") from None
    return dict(version=2, mode="strips", batches=len(records), verified=len(verified),
                skipped=skipped, metrics=verified, sha256={k: hashlib.sha256(v).hexdigest()
                                                         for k, v in files.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--factors", required=True, type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.revision and not re.fullmatch("[0-9a-f]{40}", args.revision):
        parser.error("supply the full commit ID")
    try:
        result = report(args.graph, args.trace, args.factors)
        if args.binary:
            result["binary_sha256"] = hashlib.sha256(args.binary.read_bytes()).hexdigest()
        if args.revision:
            result["revision"] = args.revision
    except (KeyError, TypeError, UnicodeError, OSError):
        parser.error("invalid or unreadable graph, trace, factors or binary")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
