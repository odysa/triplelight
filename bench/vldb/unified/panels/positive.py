"""Freeze or replay positive intersections and three-edge joins from sorted ID triples."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from .answers import SPO, evaluate, rows
from .witnesses import select


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def identity(path, supplied):
    """Prefer a recorded hash and reject disagreements across declarations."""
    native = path.with_name("native.json")
    if native.exists():
        original = json.loads(native.read_bytes())["dump_sha256"]
        if supplied and original != supplied:
            raise ValueError("native and supplied row hashes disagree")
        supplied = original
    if not isinstance(supplied, str) or not re.fullmatch("[0-9a-f]{64}", supplied):
        raise ValueError("need native.json or --rows-sha256 for this precise ID assignment")
    return supplied


def build(path, expected=None, scratch=None, limit=None):
    if limit is not None and limit < 1:
        raise ValueError("discovery row limit must be positive")
    digest = identity(path, expected)
    requests, study = select(rows(path, digest), scratch, limit)
    distinct, outcomes = evaluate(path, digest, requests)
    if not requests:
        raise ValueError("no positive operation found")
    full = study["discovery_rows"] == distinct
    queries, results, cases = [], [], []
    for (role, args, found), (counts, answer) in zip(requests, outcomes, strict=True):
        if full and counts != found:
            raise ValueError("SQL witness counts and SPO answers differ")
        operations = ("join", "aggregate") if role == "triangle" else ("intersect", "intersect_count")
        for op, proof in zip(operations, (answer.record(), answer.aggregate()), strict=True):
            index = len(queries)
            query = {op: args}
            cohort = "positive-" + role
            queries.append(query)
            results.append(dict(slot=index, op=op, cohort=cohort, **proof))
            cases.append(dict(slot=index, query_sha256=sha256(encode(query)).hexdigest(),
                              answer_sha256=proof["sha256"], discovery=found, actual=counts))
    if len({case["query_sha256"] for case in cases}) != len(queries):
        raise ValueError("duplicate selected query")
    packet = {"queries.json": encode(queries), "expected.json": encode(results)}
    size = path.stat().st_size
    manifest = dict(format="unified-positive-v1", input_sha256=digest, input_bytes=size,
                    distinct=distinct, duplicates=size // SPO.size - distinct,
                    discovery=study, full_discovery=full, cases=cases,
                    files={k: sha256(v).hexdigest() for k, v in packet.items()})
    packet["manifest.json"] = encode(manifest)
    return packet


def run(path, folder, expected=None, scratch=None, limit=None, check=False):
    if check:
        published = json.loads((folder / "manifest.json").read_bytes())
        expected = expected or published["input_sha256"]
        if limit is None:
            limit = published["discovery"]["limit"]
    packet = build(path, expected, scratch, limit)
    if not check:
        folder.mkdir()
    for name, data in packet.items():
        target = folder / name
        if check:
            if target.read_bytes() != data:
                raise ValueError(f"changed {name}")
        else:
            target.write_bytes(data)
    return {name: sha256(data).hexdigest() for name, data in packet.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--scratch", type=Path, help="parent directory for the private SQLite file")
    parser.add_argument("--rows-sha256", help="required unless native.json accompanies the dump")
    parser.add_argument("--discovery-rows", type=int, help="limit the discovery prefix, never the answers")
    parser.add_argument("--check", action="store_true", help="rebuild and compare the existing packet")
    args = parser.parse_args()
    hashes = run(args.rows, args.folder, args.rows_sha256, args.scratch, args.discovery_rows, args.check)
    print(json.dumps(hashes, sort_keys=True))
