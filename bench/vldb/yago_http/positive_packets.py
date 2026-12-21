"""Translate the frozen positive ID packets to unordered SELECT bags and COUNT(*)."""

from bisect import bisect_left
from hashlib import file_digest, sha256
import json
from pathlib import Path
import struct
import sys

sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "yago"))
from yago_cases import template
from yago_oracle import Literal, count, signature
from yago_source import require

BASE = Path(__file__).resolve().parents[1]
MANIFESTS = {
    "compact": "b4f5f693804b7ea975b1fefb3eafe71a743902e16e26caa6ee7f59793b552b74",
    "expanded": "4bb057ed65bf8dbac65c098955728593436588500957bb163bddf02b35eeb181",
}
REFERENCE = BASE.parent / "results" / "system-yago-v1"
ORDERS = {0: (0, 1, 2), 1: (0, 2, 1), 5: (2, 1, 0)}
MASK = (1 << 60) - 1
SPO = struct.Struct("<QQQ")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load(folder, scale):
    path = folder / scale / "manifest.json"
    require(digest(path) == MANIFESTS[scale], "different positive packet")
    manifest = json.loads(path.read_bytes())
    for name, value in manifest["files"].items():
        require(digest(path.with_name(name)) == value, "changed packet content")
    queries, expected = (json.loads(path.with_name(f"{p}.json").read_bytes()) for p in ("queries", "expected"))
    require(len(queries) == len(expected) == len(manifest["cases"]) == 106, "packet size")
    return manifest, queries, expected


def code(i, word):
    require(word.startswith((b"<", b'"')) and i <= MASK, "unsupported YAGO term")
    return i | ((1 if word.startswith(b"<") else 3) << 60)


def word(terms, value):
    token = terms[value & MASK]
    require(code(value & MASK, token) == value, "wrong tag for the term")
    return token.decode("utf-8")


def rebuild(path, manifest, nt):
    """Only for these two byte-pinned, canonical, blank-node-free YAGO projections."""
    require(digest(path) == nt, "wrong graph")

    def triples():
        with path.open("rb") as stream:
            for line in stream:
                require(line.endswith(b" .\n"), "noncanonical line")
                yield line[:-3].split(b" ", 2)

    terms = sorted({token for row in triples() for token in row})
    ids = {token: code(i, token) for i, token in enumerate(terms)}
    rows = sorted((ids[s], ids[p], ids[o]) for s, p, o in triples())
    proof = sha256()
    for row in rows:
        proof.update(SPO.pack(*row))
    require(len(rows) == manifest["distinct"] and proof.hexdigest() == manifest["input_sha256"],
            "coded relation differs from the unified panel")
    return terms, rows


def answers(queries, rows):
    """Index only requested pairs. Use the sorted relation directly for joins."""
    lists = {tuple(key): set() for q in queries for key in q.get("intersect", [])}
    for s, p, o in rows:
        for key, value in (((0, s, p), o), ((1, s, o), p), ((5, o, p), s)):
            if key in lists:
                lists[key].add(value)

    def lookup(s, p):
        rank = bisect_left(rows, (s, p))
        while rank < len(rows) and rows[rank][:2] == (s, p):
            yield rows[rank][2]
            rank += 1

    for query in queries:
        if "join" in query:
            s, (p, q, r) = query["join"]
            final = set(lookup(s, r))
            yield [(x, y) for x in lookup(s, p) for y in lookup(x, q) if y in final]
        else:
            a, b = query["intersect"]
            yield [(x,) for x in sorted(lists[tuple(a)] & lists[tuple(b)])]


def projection(terms, query):
    """No DISTINCT or endpoint-only projection. A join outputs both witness and endpoint."""
    if "join" in query:
        source, predicates = query["join"]
        s = word(terms, source)
        p, q, r = (word(terms, x) for x in predicates)
        return ["x", "y"], f"{s} {p} ?x . ?x {q} ?y . {s} {r} ?y"
    pieces = []
    for order, left, right in query["intersect"]:
        a, b, c = ORDERS[order]
        atoms = [""] * 3
        atoms[a], atoms[b], atoms[c] = word(terms, left), word(terms, right), "?x"
        pieces.append(" ".join(atoms))
    return ["x"], " . ".join(pieces)


def term(token):
    if token.startswith("<"):
        return token[1:-1]
    import pyoxigraph as ox
    row, = ox.parse(input=f"<urn:s> <urn:p> {token} .".encode(), format=ox.RdfFormat.N_TRIPLES)
    value = row.object
    return Literal(value.value, value.datatype.value, value.language)


def verify_ids(rows, proof, scalar):
    m = len(rows)
    require(m > 0, "empty positive operation")
    raw = [(m, 0)] if scalar else rows
    digest_ids = sha256()
    folded = 0
    mask = (1 << 64) - 1
    for row in raw:
        for value in row:
            digest_ids.update(value.to_bytes(8, "little"))
            folded = (((folded << 7) | (folded >> 57)) + value) & mask
    require((proof["rows"], proof["scalar"], proof["fold"], proof["sha256"]) ==
            (len(raw), str(m) if scalar else None, folded, digest_ids.hexdigest()), "changed coded answer")


def convert(panel, packets, scale):
    manifest, queries, expected = load(packets, scale)
    graph = json.loads((REFERENCE / "manifest.json").read_bytes())["graphs"][scale]
    terms, rows = rebuild(panel / f"{scale}.nt", manifest, graph["sha256"])
    cases, texts = [], {}
    for index, result in enumerate(answers(queries[::2], rows)):
        first = queries[2 * index]
        names, pattern = projection(terms, first)
        for scalar in (False, True):
            slot = 2 * index + scalar
            proof = expected[slot]
            op = ("join", "aggregate")[scalar] if len(names) == 2 else ("intersect", "intersect_count")[scalar]
            require(queries[slot] == {op: next(iter(first.values()))} and
                    (proof["slot"], proof["op"]) == (slot, op), "sibling queries differ")
            verify_ids(result, proof, scalar)
            label = f"id-{slot:03}"
            select = "(COUNT(*) AS ?n)" if scalar else " ".join("?" + name for name in names)
            texts[label] = f"SELECT {select} WHERE {{ {pattern} }}"
            typed = count(len(result)) if scalar else signature(
                names, ([term(word(terms, key)) for key in row] for row in result))
            cases.append(dict(template(label, texts[label]), family=proof["cohort"], op=op,
                              typed=typed, scalar=scalar))
    data = dict(format="yago-id-sparql-v1", packet=MANIFESTS[scale], terms=len(terms), triples=len(rows),
                nt=graph["sha256"], input_sha256=manifest["input_sha256"], cases=cases)
    return data, texts
