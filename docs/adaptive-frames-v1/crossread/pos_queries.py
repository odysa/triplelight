#!/usr/bin/env python3
"""Check small POS-focused SPARQL bags over local sliced and control stores."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "wdbench"))
from worker import DeadlineExceeded, session


# This pilot targets simple IRI-only inputs with no escaped terms.
# Reject other records so an incomplete input parse cannot silently pass.
TRIPLE = re.compile(r"<([^<>\s\\]+)>\s+<([^<>\s\\]+)>\s+<([^<>\s\\]+)>\s*\.")
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def digest(values):
    return sha(json.dumps(sorted(values), separators=(",", ":")).encode())


@dataclass(frozen=True)
class Case:
    kind: str
    text: str
    answers: tuple


def workload(lines, groups):
    pairs = defaultdict(set)
    neighbors = defaultdict(set)
    for line in lines:
        match = TRIPLE.fullmatch(line.strip())
        if not match:
            raise ValueError("expected one simple IRI-only triple per line")
        s, p, o = match.groups()
        pairs[p, o].add(s)
        neighbors[s].add((p, o))
    ranked = sorted(pairs, key=lambda key: (-len(pairs[key]), key))
    if len(ranked) < groups or groups < 2:
        raise ValueError("not enough distinct IRI predicate/object pairs")
    # Reserve half of the slots for nonempty joins where the graph permits.
    selected = ranked[:groups - groups // 2]
    for key in ranked[len(selected):]:
        if len(selected) == groups:
            break
        if any(len(neighbors[s]) > 1 for s in pairs[key]):
            selected.append(key)
    if len(selected) < groups:
        fixed = set(selected)
        rest = [key for key in ranked if key not in fixed]
        selected.extend(rest[:groups - len(selected)])
    for i, (p, o) in enumerate(selected):
        subjects = pairs[p, o]
        anchor = min(subjects)
        pattern = f"?s <{p}> <{o}>"
        yield Case("lookup", f"SELECT ?s WHERE {{ {pattern} }}", tuple(subjects))
        yield Case("count", f"SELECT (COUNT(?s) AS ?n) WHERE {{ {pattern} }}", (str(len(subjects)),))
        yield Case("filter", f"SELECT ?s WHERE {{ {pattern} FILTER(?s != <{anchor}>) }}",
                   tuple(subjects - {anchor}))
        common = Counter(pair for s in subjects for pair in neighbors[s] if pair != (p, o))
        q, r = (min(common, key=lambda pair: (-common[pair], pair)) if common
                else selected[(i + 1) % groups])
        yield Case("join", f"SELECT ?s WHERE {{ {pattern} . ?s <{q}> <{r}> }}",
                   tuple(subjects & pairs[q, r]))
        yield Case("union", f"SELECT ?s WHERE {{ {{ {pattern} }} UNION "
                   f"{{ {pattern} FILTER(?s = <{anchor}>) }} }}", (*subjects, anchor))


def typed_bag(kind, body):
    result = json.loads(body)
    variable = "n" if kind == "count" else "s"
    if result["head"]["vars"] != [variable]:
        raise ValueError("wrong projection")
    values = []
    for binding in result["results"]["bindings"]:
        value = binding[variable]["value"]
        term = {"type": "uri", "value": value}
        if kind == "count":
            term = {"type": "literal", "value": value, "datatype": INTEGER}
        if binding != {variable: term} or not isinstance(value, str):
            raise ValueError("unexpected typed binding")
        values.append(value)
    return values


def replay(args):
    with args.source.open() as source:
        queries = list(workload(source, args.groups))
    source_hash = file_hash(args.source)
    layouts = {arm: file_hash(args.stores / arm.partition("@")[0] / "db" / "pos")
               for arm in args.arms}
    failures = 0
    for mode in args.modes:
        executable = args.release / ("triplelight" if mode == "http" else "wdbench-ids")
        binary_hash = file_hash(executable)
        for i, case in enumerate(queries):
            query = case.text.encode()
            expected = digest(case.answers)
            offset = i % len(args.arms)
            arms = args.arms[offset:] + args.arms[:offset]
            for round_id, order in enumerate([arms, arms[::-1]]):
                for arm in order:
                    store, _, limit = arm.partition("@")
                    os.environ["TL_POS_COALESCE_BYTES"] = limit or "0"
                    config = SimpleNamespace(store=args.stores / store / "db", cache_mb=64, timeout=5,
                                             memory_mb=128, max_rows=100_000, max_bytes=16 << 20,
                                             grace=2, startup_timeout=15, expected_triples=args.triples)
                    with session(mode, executable, config) as worker:
                        for stage in ["fresh", "repeat"]:
                            receipt = dict(label=args.label, source_sha256=source_hash, mode=mode,
                                           binary_sha256=binary_hash, pos_sha256=layouts[arm],
                                           query=i, kind=case.kind,
                                           query_sha256=sha(query), expected_sha256=expected,
                                           expected_count=len(case.answers), arm=arm, round=round_id,
                                           stage=stage, status="worker_error")
                            try:
                                record, body = worker.ask(query)
                                receipt.update(record)
                                if record["status"] == "ok":
                                    values = typed_bag(case.kind, body)
                                    actual = digest(values)
                                    receipt.update(actual_sha256=actual, actual_count=len(values))
                                    if expected != actual or receipt.get("id_rows", len(values)) != len(values):
                                        receipt["status"] = "wrong_answer"
                            except (KeyError, OSError, ValueError, TypeError, DeadlineExceeded, RuntimeError) as exc:
                                receipt.update(status="worker_error", error=type(exc).__name__)
                            print(json.dumps(receipt, separators=(",", ":")), flush=True)
                            failures += receipt["status"] != "ok"
                            if receipt["status"] != "ok":
                                break
    return int(failures != 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("stores", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--arms", nargs="+", required=True)
    parser.add_argument("--modes", nargs="+", choices=["http", "ids"], default=["http", "ids"])
    parser.add_argument("--groups", type=int, default=12)
    parser.add_argument("--triples", type=int, default=65537)
    args = parser.parse_args()
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+(?:@[0-9]+)?", arm) for arm in args.arms):
        parser.error("expected a store basename with optional @gap")
    if any(int(arm.partition("@")[2] or "0") > 65535 for arm in args.arms):
        parser.error("the gap must be an unsigned 16-bit number")
    if len(set(args.arms)) != len(args.arms) or len(set(args.modes)) != len(args.modes):
        parser.error("expected distinct arms and modes")
    return replay(args)


if __name__ == "__main__":
    sys.exit(main())
