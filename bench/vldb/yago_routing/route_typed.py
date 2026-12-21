"""A deterministic typed check of the YAGO three-pattern family on answer-sufficient projections."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from route_layout import require
from demand_profile import digest
from positive_packets import REFERENCE
from yago_cases import XSD, encoded
from yago_graph import OX
from yago_oracle import Literal, count, signature
from run_queries import canonical

SLOTS = 24
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"(?:@([a-zA-Z0-9-]+)|\^\^<([^>]+)>)?')
ESCAPE = re.compile(r'\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)')
ESCAPES = {"b": "\b", "n": "\n", "r": "\r", "f": "\f", "t": "\t", "'": "'", '"': '"', "\\": "\\"}


def lexical(value):
    def unescape(match):
        token = match.group(1)
        return ESCAPES[token] if len(token) == 1 else chr(int(token[1:], 16))
    return ESCAPE.sub(unescape, value)


def term(token):
    text = token.decode()
    if text.startswith("<") and text.endswith(">"):
        return lexical(text[1:-1])
    value = LITERAL.fullmatch(text)
    require(value is not None, "unsupported canonical literal")
    body, language, datatype = value.groups()
    return Literal(lexical(body), lexical(datatype) if datatype else XSD + "string", language)


def stream(path):
    with path.open("rb") as source:
        for line in source:
            require(line.endswith(b" .\n"), "noncanonical YAGO row")
            yield line, line[:-3].split(b" ", 2)


def choose(path, n):
    anchors = {}
    wanted = {(2 * i + 1) * n // (2 * SLOTS) for i in range(SLOTS)}
    for line, (_, row) in enumerate(stream(path)):
        if line in wanted:
            anchors[line] = row
    require(len(anchors) == SLOTS and line + 1 == n, "anchor coverage")
    values = {s: set() for s, _, _ in anchors.values()}
    for _, (s, _, o) in stream(path):
        if s in values:
            values[s].add(o)
    for line, (s, p, o) in anchors.items():
        yield line, "mirror", (s, p, o, o)
        objects = sorted(values[s], key=lambda t: (t.startswith(b'"'), t))
        following = objects[(objects.index(o) + 1) % len(objects)]
        yield line, "next", ((s, p, o, following) if following != o else None)


def collect(path, assignments):
    anchors = [k for _, _, k in assignments if k]
    first = {(p, o): set() for _, p, o, _ in anchors}
    second = {(s, t): set() for s, _, _, t in anchors}
    for _, (s, p, o) in stream(path):
        if (p, o) in first:
            first[p, o].add(s)
        if (s, o) in second:
            second[s, o].add(p)
    last = {(x, q): [] for s, p, o, t in anchors for x in first[p, o] for q in second[s, t]}
    support = []
    for line, (s, p, o) in stream(path):
        if (p, o) in first or (s, o) in second or (s, p) in last:
            support.append(line)
        if (s, p) in last:
            last[s, p].append(o)
    return support, first, second, last


def check(ox, path, source):
    require(digest(path) == source["sha256"], "changed graph")
    slots = list(choose(path, source["triples"]))
    support, first, second, last = collect(path, slots)
    content = b"".join(support)
    results = []
    status = None
    try:
        store = ox.Store()
        store.load(input=content, format=ox.RdfFormat.N_TRIPLES)
        require(len(store) == len(support), "projected row count differs")
    except Exception as exc:
        status = type(exc).__name__
    for line, family, keys in slots:
        row = dict(line=line, family=family)
        if keys is None:
            results.append(dict(row, status="single_object"))
            continue
        s, p, o, t = keys
        bag = [(q, v, x) for x in first[p, o] for q in second[s, t] for v in last[x, q]]
        require(any(x == s and v == t for _, v, x in bag), "lost positive witness")
        expected = signature(["q", "v", "x"], ((term(q), term(v), term(x)) for q, v, x in bag))
        pattern = b"?x " + p + b" " + o + b" . " + s + b" ?q " + t + b" . ?x ?q ?v"
        for op, projection, target in (("select", "?q ?v ?x", expected), ("count", "(COUNT(*) AS ?n)", count(len(bag)))):
            query = f"SELECT {projection} WHERE {{ {pattern.decode()} }}"
            record = dict(row, op=op, query=sha256(query.encode()).hexdigest(), expected=target)
            if status:
                results.append(dict(record, status="load_error", reason=status))
                continue
            try:
                result = store.query(query).serialize(format=ox.QueryResultsFormat.JSON)
                observed = canonical(result, ordered=False)
                results.append(dict(record, actual=observed, status="ok" if observed == target else "mismatch"))
            except Exception as exc:
                results.append(dict(record, status="query_error", reason=type(exc).__name__))
    require(digest(path) == source["sha256"], "graph changed during replay")
    return dict(nt=source["sha256"], rows=source["triples"], retained=len(support),
                support_sha256=sha256(content).hexdigest(), cases=results)


def main():
    import pyoxigraph as ox

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pack", action="store_true")
    args = parser.parse_args()
    require(ox.__version__ == OX, "unexpected PyOxigraph version")
    graphs = json.loads((REFERENCE / "manifest.json").read_bytes())["graphs"]
    records = {}
    for label in ("compact", "expanded"):
        outcome = check(ox, args.panel / f"{label}.nt", graphs[label])
        records[label] = outcome
        print(label, outcome["retained"], Counter(row["status"] for row in outcome["cases"]), flush=True)
    content = encoded(dict(engine="PyOxigraph", version=ox.__version__, slots=SLOTS, graphs=records))
    if args.pack:
        with args.output.open("xb") as stream:
            stream.write(content)
    else:
        require(args.output.read_bytes() == content, "typed replay differs")


if __name__ == "__main__":
    main()
