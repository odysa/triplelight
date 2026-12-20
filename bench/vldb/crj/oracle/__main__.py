"""Check private CRJ batches or traces. Only anonymous counts and digests leave this command."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from .cover import evaluate
from .factor_trace import assess_factor
from .graph import Graph, LimitExceeded, pairs
from .replay import assess


def check_case(batch, case):
    keys = pairs(batch["pairs"])
    shape = len(keys), len({s for s, _ in keys}), len({t for _, t in keys})
    if shape != (case["pairs"], case["sources"], case["targets"]):
        raise ValueError("trace cardinalities disagree with fixture manifest")
    if any(batch[k] is not case[k] for k in ("predicate_known", "plus", "inverse")):
        raise ValueError("trace flags disagree with fixture manifest")


def report(graph_path, source, mode, manifest=None, factors=None):
    raw = graph_path.read_bytes()
    obj = json.loads(raw)
    graph = Graph(obj["nodes"], obj["edges"], obj.get("predicate_known", True))
    cases = None
    if factors:
        if mode != "replay" or manifest:
            raise ValueError("factors require replay without a manifest")
        factor_bytes = factors.read_bytes()
        fixtures = factor_bytes.splitlines()
    if manifest:
        if mode == "simulate":
            raise ValueError("the fixture manifest applies only to actual traces")
        manifest_bytes = manifest.read_bytes()
        cases = [case for case in json.loads(manifest_bytes)["cases"] if case["eligible"]]
        absent = Graph(graph.nodes, [], predicate_known=False)
    digest = hashlib.sha256()
    rows, skipped = [], []
    batches = 0
    with source.open("rb") as f:
        for i, line in enumerate(f):
            digest.update(line)
            batches += 1
            try:
                batch = json.loads(line)
                if factors:
                    if i >= len(fixtures):
                        raise ValueError("missing factor fixture")
                    rows.append(assess_factor(graph, batch, json.loads(fixtures[i]), i))
                    continue
                active = graph
                if cases is not None:
                    if i >= len(cases):
                        raise ValueError("extra trace batch")
                    check_case(batch, cases[i])
                    if not cases[i]["predicate_known"]:
                        active = absent
                if mode == "cover":
                    rows.extend(evaluate(active, batch, i))
                else:
                    rows.extend(assess(active, batch, i, mode == "replay"))
            except LimitExceeded as exc:
                skipped.append(dict(batch=i, reason=str(exc)))
            except (ArithmeticError, ValueError) as exc:
                raise ValueError(f"batch {i}: {exc}") from None
    if batches == 0:
        raise ValueError("empty batch source")
    result = dict(version=1, mode=mode, graph_sha256=hashlib.sha256(raw).hexdigest(),
                  input_sha256=digest.hexdigest(), batches=batches, verified=batches - len(skipped),
                  row_kind="input_occurrences" if mode == "simulate" else "distinct_keys",
                  skipped=skipped, metrics=rows)
    if cases is not None:
        if batches != len(cases):
            raise ValueError("missing trace batch")
        result["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    if factors:
        if batches != len(fixtures):
            raise ValueError("missing factor trace")
        result["factors_sha256"] = hashlib.sha256(factor_bytes).hexdigest()
        result["row_kind"] = "factor_occurrences"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("simulate", "replay", "cover"))
    parser.add_argument("graph", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--manifest", type=Path, help="check every eligible fixture in order, including absent predicates")
    parser.add_argument("--factors", type=Path, help="check paired or hub pivots against complete factor products")
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.revision and not re.fullmatch("[0-9a-f]{40}", args.revision):
        parser.error("supply the full commit ID")
    try:
        result = report(args.graph, args.source, args.mode, args.manifest, args.factors)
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
