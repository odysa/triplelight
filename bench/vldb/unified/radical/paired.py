#!/usr/bin/env python3
"""Reproduce the exact citation endpoint product. No real timings are exported."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import struct
import subprocess

from ledger import digest
from paths import LAYOUTS


def nt(path):
    with path.open("rb") as data:
        for line in data:
            s, p, o, dot = line.split()
            row = (s, p, o)
            if dot != b"." or not all(x.startswith(b"<") and x.endswith(b">") for x in row):
                raise ValueError("fixture must contain only simple IRI triples")
            yield row


def reconstruct(folder):
    """Ordinal assignment is restricted to this IRI-only numeric fixture."""
    text = folder / "graph.nt"
    terms = sorted({x for row in nt(text) for x in row})
    ids = {x: (1 << 60) + i for i, x in enumerate(terms)}
    rows = sorted({tuple(ids[v] for v in row) for row in nt(text)})
    supplied = folder / "rows.bin"
    native = json.loads((folder / "native.json").read_bytes())
    if len(rows) != native["rows"] or digest(supplied) != native["dump_sha256"]:
        raise ValueError("unexpected source size or digest")
    with supplied.open("rb") as dump:
        for number, row in enumerate(rows):
            if dump.read(24) != struct.pack("<QQQ", *row):
                raise ValueError(f"dictionary mismatch at triple {number}")
        if dump.read(1):
            raise ValueError("trailing bytes in native dump")
    return ids, rows


def extract(query, ids):
    found = re.findall(r"VALUES\s+\?([so])\s*\{([^}]*)\}", query)
    if [role for role, _ in found] != ["s", "o"]:
        raise ValueError("expected independent VALUES arms")
    left, right = ([ids[x.encode()] for x in terms.split()] for _, terms in found)
    predicate, = re.findall(r"\?s\s+(<[^>]+>)\+\s+\?o", query)
    return left, right, ids[predicate.encode()]


def closure(rows, p, left, right):
    adjacency = defaultdict(list)
    for s, q, o in rows:
        if p != q:
            raise ValueError("expected a single citation predicate")
        adjacency[s].append(o)
    output = []
    for source, first in sorted(Counter(left).items()):
        seen = set()
        todo = [source]
        while todo:
            for x in adjacency[todo.pop()]:
                if x not in seen:
                    seen.add(x)
                    todo.append(x)
        for target, second in sorted(Counter(right).items()):
            if target in seen:
                output.append([source, target, first * second])
    return output


def execute(exe, layout, dump, payload, p, answer):
    cmd = [exe, layout, "paired", "0", dump]
    result = subprocess.run(cmd, input=payload, capture_output=True, text=True, check=True)
    info = {}
    for line in result.stdout.splitlines():
        raw = dict(field.split("=", 1) for field in line.split())
        raw.pop("ns", None)
        if "query" not in raw:
            if int(raw["p"]) != p:
                raise ValueError("wrong predicate")
            info["image_bytes"] = int(raw["bytes"])
            continue
        if raw.pop("query") != "weighted" or int(raw["answer"]) != answer:
            raise ValueError("weighted count disagrees with independent closure")
        method = raw.pop("method")
        info[method] = {k: int(v) if v.isdigit() else v for k, v in raw.items()}
    if set(info) != {"image_bytes", "search", "quotient"} or info["quotient"]["decoded"]:
        raise ValueError("missing or incomplete observations")
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    source = args.sources / "l4-pilot-citations"
    query = args.sources / "l4-cases01-citations" / "queries.json"
    lookup = args.sources / "l4-terms-citations.json"
    queries = json.loads(query.read_bytes())
    ids, rows = reconstruct(source)
    if b"<urn:tl:absent:node>" in ids:
        raise ValueError("absent term is present")
    ids[b"<urn:tl:absent:node>"] = (1 << 64) - 1
    for name, number in json.loads(lookup.read_bytes()).items():
        if ids[name.encode()] != number:
            raise ValueError("independent endpoint dictionary mismatch")
    left, right, p = extract(queries["weighted"], ids)
    if (left, right, p) != extract(queries["closure"], ids):
        raise ValueError("different VALUES product")
    bag = closure(rows, p, left, right)
    answer = sum(mult for _, _, mult in bag)
    payload = "".join(f"{side} {x}\n" for side, arm in (("L", left), ("R", right)) for x in arm)
    dump = source / "rows.bin"
    cases = {layout: execute(args.exe, layout, dump, payload, p, answer) for layout in LAYOUTS}
    result = dict(inputs={f.name: digest(f) for f in (query, source / "graph.nt", dump, lookup)},
                  verified_rows=len(rows), dictionary_terms=len(ids) - 1, predicate=p,
                  left=left, right=right, demands=len(set(left)) * len(set(right)),
                  distinct_matches=len(bag), count=answer, closure_bag=bag, cases=cases)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
