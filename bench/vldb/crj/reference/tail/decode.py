"""Resolve distinct IDs from completed rows and calculate typed multiset digests."""

from base64 import b64decode
from array import array
from pathlib import Path
import argparse
import hashlib
import json
import struct
import subprocess

from project import (
    CONTROLS,
    HERE,
    WD,
    anchor_inputs,
    compile_java,
    hdt,
    mapping,
    reference,
    require,
    stamp,
    write,
)


def term(parts):
    tag, *fields = parts
    value, *suffix = [b64decode(f, validate=True).decode("utf-8") for f in fields]
    if tag == "U":
        require(not suffix, "URI metadata")
        return dict(type="uri", value=value)
    if tag == "B":
        require(not suffix, "blank metadata")
        return dict(type="bnode", value=value)
    require(tag == "L", "unresolved RDF node")
    lang, datatype = suffix
    node = dict(type="literal", value=value)
    if lang:
        node["xml:lang"] = lang
    elif datatype and datatype != "http://www.w3.org/2001/XMLSchema#string":
        node["datatype"] = datatype
    return node


def ids(path):
    result = array("I")
    raw = path.read_bytes()
    result.frombytes(raw)
    require(result.itemsize == 4, "need u32")
    if struct.pack("I", 1)[0] != 1:
        result.byteswap()
    return result


def typed(names, path, terms, blanks):
    width = len(names)
    source = ids(path)
    require(len(source) % width == 0, "truncated rows")
    included = blanks.intersection(source)
    if included:
        # A single distinct blank admits a unique change of label.
        require(
            len(included) == 1,
            "multiple blank nodes require a separate isomorphism check",
        )
        terms[next(iter(included))] = b'{"type":"bnode","value":"b0"}'
    rows = [
        b"[" + b",".join(terms[v] for v in source[i : i + width]) + b"]"
        for i in range(0, len(source), width)
    ]
    rows.sort()
    sha = hashlib.sha256(json.dumps(names).encode())
    for row in rows:
        sha.update(b"\n")
        sha.update(row)
    if included:
        return {
            "rows": len(rows),
            "blank_nodes": len(included),
            "blank_cells": sum(v in blanks for v in source),
            "normalized_bag_sha256": sha.hexdigest(),
        }
    return [len(rows), sha.hexdigest()]


def outputs(paths):
    result = {}
    for log, base in paths:
        for entry in log.read_text().splitlines():
            label, width, count, elapsed = entry.split()
            f = base / (label + ".bin")
            key = label.replace("-", "/")
            require(
                key not in result and int(width) * int(count) * 4 == f.stat().st_size,
                "corrupt result",
            )
            result[key] = (f, int(width))
    return result


def resolve(args, rows):
    info = json.loads((args.slice / "registration.json").read_bytes())
    out = args.output
    out.mkdir()
    keys = set()
    for path, _ in rows.values():
        keys.update(ids(path))
    keys.discard(0)
    (out / "keys.bin").write_bytes(b"".join(struct.pack("<I", k) for k in sorted(keys)))
    print(
        "resolving", len(keys), "terms from", len(rows), "completed queries", flush=True
    )
    java = compile_java(args, [WD / "jena/HdtVariant.java", HERE / "Resolve.java"])
    plan = mapping(WD / "variant.json", info)
    subprocess.run(
        [
            *java,
            "Resolve",
            args.store,
            str(args.expected_triples),
            out,
            args.slice / "catalog.txt",
            str(args.expected_subjects),
            args.index / "reverse.foq",
            *plan,
        ],
        check=True,
        timeout=args.timeout,
    )
    write(out / "decode.json", {k: stamp(out / k) for k in ("keys.bin", "terms.tsv")})


def calculate(rows, folder, names):
    terms = {0: b"null"}
    with (folder / "terms.tsv").open() as f:
        for line in f:
            k, *parts = line.rstrip("\n").split("\t")
            require(int(k) not in terms, "duplicate ID")
            terms[int(k)] = json.dumps(
                term(parts), sort_keys=True, separators=(",", ":")
            ).encode()
    blanks = {k for k, v in terms.items() if v.startswith(b'{"type":"bnode"')}
    known = reference("full") | anchor_inputs()[0]["answers"]
    result = {}
    for k, (path, width) in rows.items():
        require(width == len(names[k]), "projection mismatch")
        result[k] = typed(names[k], path, terms, blanks)
        if k in known and known[k] != result[k]:
            print("reference disagreement", k, known[k], result[k])
    write(folder / "answers.json", result)
    require(
        all(k in result and known[k] == result[k] for k in CONTROLS),
        "failed independent controls",
    )
    print("all", len(CONTROLS), "typed controls matched", flush=True)
    return result


if __name__ == "__main__":
    from prepare import cases

    p = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(p)
    for item in ("source", "slice", "index"):
        p.add_argument("--" + item, required=True, type=Path)
    p.add_argument("--timeout", type=int, default=1800)
    p.add_argument("--attempt", nargs=2, action="append", required=True, type=Path)
    a = p.parse_args()
    hdt.validate(p, a)
    require(a.fixture_triples is None, "fixed graph")
    results = outputs(a.attempt)
    resolve(a, results)
    calculate(
        results, a.output, {q.key: sorted(q.variables) for q in cases(a.source, "full")}
    )
