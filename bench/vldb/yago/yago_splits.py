"""Rerun the three split labels. Diagnostic normalizations never change the primary targets."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path

from yago_cases import LANG, XSD, cases, template
from yago_graph import SCALES
from yago_reference import (DeadlineExceeded, HEAP, Reference, TIMEOUT, canonical, controls, digest,
                            options, session, subjects)
from yago_source import require

CHECKS = ("labels", "population", "literal-identity")


def explain(label, body):
    data = json.loads(body)
    rows = data["results"]["bindings"]
    changes = Counter()
    for row in rows:
        if label == "labels":
            cell = row["name"]
            tag = cell["xml:lang"]
            if tag.lower() != tag:
                changes["mixed_case"] += 1
                cell["xml:lang"] = tag.lower()
        elif label == "population":
            cell = row["p"]
            require(cell["datatype"] == XSD + "decimal", "different population datatype")
            raw = cell["value"]
            if raw.startswith("+"):
                changes["explicit_plus"] += 1
            cell["value"] = format(Decimal(raw).normalize(), "f")
        else:
            require(label == "literal-identity" and row["name"] == row["v"], "not an identity")
            cell = row["name"]
            # Use the first occurrence in the query to identify repeated input terms.
            pos = LANG.index((cell["value"], cell["xml:lang"]))
            changes["position_" + str(pos)] += 1
    return dict(typed=canonical(body, False), diagnostic=canonical(json.dumps(data), False),
                observations=dict(changes))


def replay(root, java, scale):
    directory = root / scale
    source = root / (scale + ".nt")
    manifest = json.loads((directory / "manifest.json").read_bytes())
    require(digest(source) == manifest["nt"] and digest(directory / "queries.json") ==
            manifest["queries_sha256"], "input changed")
    meta, commands = subjects(java, source, source)
    meta["jvm"] = [HEAP, *meta["jvm"][1:]]
    commands["arq"][1] = HEAP
    limits = options(manifest["triples"], TIMEOUT)
    with (directory / "diagnostic.jsonl").open("x") as out, controls({}):
        print(json.dumps(dict(nt=manifest["nt"], metadata=meta, cases=list(CHECKS)),
                         sort_keys=True), file=out, flush=True)
        for key, command in commands.items():
            with session("ref", command, limits, Reference) as worker:
                for label in CHECKS:
                    query = cases()[label]
                    row = dict(template(label, query), engine=key)
                    try:
                        result, body = worker.ask(query.encode())
                        row.update(status=result["status"])
                        if row["status"] == "ok":
                            row.update(explain(label, body))
                    except (RuntimeError, OSError, DeadlineExceeded, TimeoutError, ValueError, KeyError,
                            TypeError, ArithmeticError) as exc:
                        row.update(status="diagnostic_error", reason=type(exc).__name__)
                    print(json.dumps(row, sort_keys=True), file=out, flush=True)
                    print(scale, key, label, row["status"], row.get("observations"), row.get("diagnostic"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("java", type=Path)
    parser.add_argument("scale", choices=SCALES)
    args = parser.parse_args()
    replay(args.root, args.java, args.scale)
