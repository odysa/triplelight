"""Check fresh SPARQL Results JSON or an embedded_bench ids passes capture."""

import csv
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import INPUTS, require, verify

HEAD = ["action", "event", "x", "y"]
LIMIT = 32 << 20


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON field")
    return result


def iri(term):
    require(isinstance(term, dict) and term.keys() == {"type", "value"}, "term fields")
    value = term["value"]
    require(term["type"] == "uri" and isinstance(value, str), "expected bound IRI")
    require(not any(c in value for c in "\t\n\r"), "ambiguous term encoding")
    return value


def check(body, expected):
    require(0 < len(body) <= LIMIT, "body size")
    doc = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(doc, dict) and doc.keys() == {"head", "results"}, "envelope")
    require(doc["head"] == {"vars": HEAD}, "projection")
    result = doc["results"]
    require(isinstance(result, dict) and result.keys() == {"bindings"}, "results")
    rows = result["bindings"]
    require(isinstance(rows, list) and len(rows) == expected[0], "row count")
    digest = hashlib.sha256()
    previous = b""
    for row in rows:
        require(isinstance(row, dict) and row.keys() == set(HEAD), "binding domain")
        line = ("\t".join(iri(row[k]) for k in HEAD) + "\n").encode("ascii")
        require(previous < line, "order or duplicate full slot")
        digest.update(line)
        previous = line
    require(digest.hexdigest() == expected[1], "ordered IRI digest")


def native(stream, keys, refs):
    for sample in range(2):
        for index, key in enumerate(keys):
            header = stream.readline(64)
            require(
                header.startswith(b"BODY ") and header.endswith(b"\n"), "frame header"
            )
            size = int(header[5:])
            require(
                0 < size <= LIMIT and header == f"BODY {size}\n".encode(), "frame size"
            )
            body = stream.read(size)
            require(len(body) == size, "short frame")
            meta = stream.readline(256)
            fields = meta.split()
            require(
                meta.endswith(b"\n")
                and len(fields) == 6
                and all(n.isdigit() for n in fields),
                "frame metadata",
            )
            require(
                tuple(map(int, fields[:3])) == (index, sample, refs[key][0]),
                "index, pass or rows",
            )
            yield key, body
    require(not stream.read(1), "trailing data")


def main(args):
    if len(args) < 4 or args[1] not in {"ids", "body"}:
        raise SystemExit(
            "compare.py GENERATED body FILE KEY | GENERATED ids CAPTURE KEY..."
        )
    root, mode, path, *keys = args
    checks = Path(root) / "inputs/checks.tsv"
    verify(checks, INPUTS["checks.tsv"])
    with checks.open(encoding="ascii") as f:
        refs = {
            r["name"]: (int(r["rows"]), r["sha256"])
            for r in csv.DictReader(f, delimiter="\t")
        }
    require(all(key in refs for key in keys), "unknown request")
    with Path(path).open("rb") as stream:
        if mode == "body":
            require(len(keys) == 1, "one query per response body")
            pairs = [(keys[0], stream.read(LIMIT + 1))]
        else:
            pairs = native(stream, keys, refs)
        for key, body in pairs:
            check(body, refs[key])
            print(
                key, refs[key][0], len(body), hashlib.sha256(body).hexdigest(), sep="\t"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
