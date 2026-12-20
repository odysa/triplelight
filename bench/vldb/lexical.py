#!/usr/bin/env python3
"""Generate mixed RDF lexical comparisons and independently enumerate their counts."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

if __package__:
    from .run_queries import canonical
else:
    from run_queries import canonical

INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def terms(i):
    text = f"réf-{i}"
    yield "uri", f"<urn:code:{i}>"
    yield "plain", f'"{text}"'
    yield "tag", f'"{text}"@{"fr" if i % 2 else "en"}'
    yield "number", f'"{i:08d}"^^<{INTEGER}>'
    yield "short", f'"réf-{i % 32}"'


def controls():
    # The reference predicates operate on the generating integers. A cast
    # strips the language tag, so a tagged needle then gives an error even
    # within a negation. Direct string functions reject IRIs and integers.
    yield "iri_prefix", "uri", 'STRSTARTS(STR(?x), "urn:code:1")', lambda i: str(i)[0] == "1"
    yield "iri_suffix", "uri", 'STRENDS(STR(?x), "23")', lambda i: i % 100 == 23
    yield "iri_direct", "uri", '!CONTAINS(?x, "unused")', lambda _: False
    yield "unicode", "plain", 'CONTAINS(?x, "éf-7")', lambda i: str(i)[0] == "7"
    yield "empty", "plain", '!STRENDS(?x, "")', lambda _: False
    yield "tag", "tag", 'STRSTARTS(?x, "ré"@FR)', lambda i: i % 2 == 1
    yield "tag_negative", "tag", '!STRENDS(?x, "7"@fr)', lambda i: i % 2 == 1 and i % 10 != 7
    yield "tag_after_cast", "tag", '!STRENDS(STR(?x), "7"@fr)', lambda _: False
    yield "numeric", "number", 'STRENDS(STR(?x), "42")', lambda i: i % 100 == 42
    yield "numeric_direct", "number", '!CONTAINS(?x, "unused")', lambda _: False
    yield "repeat", "short", 'CONTAINS(?x, "-1")', lambda i: str(i % 32)[0] == "1"
    yield "fallback", "plain", 'STRENDS(LCASE(?x), "9")', lambda i: i % 10 == 9


def prepare(args):
    out = args.directory
    out.mkdir(parents=True)
    queries = out / "queries"
    queries.mkdir()
    source = out / "data.nt"
    sha = hashlib.sha256()
    triples = 0
    with source.open("xb") as f:
        for i in range(args.items):
            for pred, obj in terms(i):
                buf = f"<urn:r{i}> <urn:{pred}> {obj} .\n".encode()
                f.write(buf)
                sha.update(buf)
                triples += 1
    answers, hashes = {}, {}
    for name, pred, expr, oracle in controls():
        query = f"SELECT (COUNT(*) AS ?n) WHERE {{ ?s <urn:{pred}> ?x . FILTER({expr}) }}\n"
        (queries / f"{name}.rq").write_bytes(query.encode())
        hashes[name] = hashlib.sha256(query.encode()).hexdigest()
        n = sum(map(oracle, range(args.items)))
        value = dict(type="literal", datatype=INTEGER, value=str(n))
        body = dict(head={"vars": ["n"]}, results={"bindings": [{"n": value}]})
        answers[name] = canonical(json.dumps(body), False)
    store = out / "store"
    subprocess.run([args.binary, "build-disk", source, store, "--orders=4",
                    "--build-external", "--parallel-load=1"], check=True)
    info = dict(triples=triples, items=args.items, answers=answers, query_sha256=hashes,
                sha256=sha.hexdigest(), manifest_sha256=hashlib.sha256((store / "MANIFEST").read_bytes()).hexdigest())
    (out / "oracle.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--items", type=int, default=65536)
    args = p.parse_args()
    if args.items < 1:
        p.error("need a positive item count")
    prepare(args)
