"""Enumerate actual BGP witnesses, test positive paths, sort complete solutions, then project."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass

IRI = r"<urn:[A-Za-z0-9@._+\-:]+>"
VAR = r"\?[a-z]+"
NODE = rf"(?:{VAR}|{IRI})"
TRIPLE = re.compile(rf"({IRI}) ({IRI}) ({IRI}) \.")
ATOM = re.compile(rf"({NODE}) ({IRI}) ({NODE})")
PATH = re.compile(rf"(\?[xy]) (\^?)({IRI})\+ (\?[xy])")
TOP = re.compile(r"SELECT (.+?) WHERE \{ (.+) \. \} ORDER BY ([?a-z() DESC]+?)(?: LIMIT (\d+) OFFSET (\d+))?")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def uri(s):
    return s if s.startswith("?") else s[1:-1]


@dataclass(frozen=True)
class Query:
    atoms: tuple
    start: str
    reverse: bool
    prop: str
    end: str
    keys: tuple
    columns: tuple
    limit: int | None
    offset: int


def parse(text):
    shown = TOP.fullmatch(text)
    require(shown, "unexpected SELECT")
    columns = tuple(shown[1].split())
    require(len(set(columns)) == len(columns) in range(1, 5), "columns")
    pieces = shown[2].split(" . ")
    require(len(pieces) == 9, "atom count")
    atoms = []
    for item in pieces[:-1]:
        triple = ATOM.fullmatch(item)
        require(triple, "unsupported graph atom")
        atoms.append(tuple(map(uri, triple.groups())))
    path = PATH.fullmatch(pieces[-1])
    require(path and path[1] != path[4], "expected positive path")
    keys = []
    for item in shown[3].split():
        desc = item.startswith("DESC(") and item.endswith(")")
        label = item[5:-1] if desc else item
        require(re.fullmatch(VAR, label), "unsupported ORDER")
        keys.append((label, desc))
    require(len(keys) in (3, 4) and set(columns) <= {k for k, _ in keys}, "uncovered column")
    limit = int(shown[4]) if shown[4] is not None else None
    return Query(
        tuple(atoms),
        path[1],
        bool(path[2]),
        uri(path[3]),
        path[4],
        tuple(keys),
        tuple(v[1:] for v in columns),
        limit,
        int(shown[5] or 0),
    )


class Graph:
    def __init__(self, graph):
        self.forward = defaultdict(lambda: defaultdict(set))
        self.inverse = defaultdict(lambda: defaultdict(set))
        self.count = 0
        names = {}
        for line in graph.decode("ascii").splitlines():
            m = TRIPLE.fullmatch(line)
            require(m, "unexpected graph term")
            s, p, o = (names.setdefault(uri(t), uri(t)) for t in m.groups())
            require(o not in self.forward[p][s], "duplicate RDF triple")
            self.forward[p][s].add(o)
            self.inverse[p][o].add(s)
            self.count += 1

    def extend(self, pattern, row):
        left, prop, right = pattern

        def bound(term):
            return row.get(term) if term.startswith("?") else term

        s, o = bound(left), bound(right)
        if s is None:
            require(o is not None, "expected at least one bound role")
            for x in self.inverse[prop].get(o, ()):
                yield row | {left: x}
        elif o is None:
            for y in self.forward[prop].get(s, ()):
                yield row | {right: y}
        elif o in self.forward[prop].get(s, ()):
            yield row

    def bgp(self, atoms, row, at=0):
        if at == len(atoms):
            yield row
            return
        for child in self.extend(atoms[at], row):
            yield from self.bgp(atoms, child, at + 1)


def positive(rel, start):
    reached = set(rel.get(start, ()))
    queue = list(reached)
    for node in queue:
        for neighbor in rel.get(node, ()):
            if neighbor not in reached:
                reached.add(neighbor)
                queue.append(neighbor)
    return reached


def answer(graph, q):
    """One path verdict per pair. Each successful BGP binding remains a separate row."""
    closure, solutions = {}, []
    adj = (graph.inverse if q.reverse else graph.forward)[q.prop]
    candidates = 0
    for row in graph.bgp(q.atoms, {}):
        candidates += 1
        root = row[q.start]
        if root not in closure:
            closure[root] = positive(adj, root)
        if row[q.end] in closure[root]:
            solutions.append(row)
    for name, desc in reversed(q.keys):
        solutions.sort(key=lambda row: row[name], reverse=desc)
    window = solutions[q.offset : None if q.limit is None else q.offset + q.limit]
    return [tuple(row["?" + v] for v in q.columns) for row in window], candidates


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def encoded(rows, columns):
    """Native SPARQL JSON serialization, including the original variable and field order."""
    yield b'{"head":{"vars":' + compact(columns) + b'},"results":{"bindings":['
    cache = {}
    for i, row in enumerate(rows):
        if i:
            yield b","
        if row not in cache:
            cache[row] = compact({k: {"type": "uri", "value": v} for k, v in zip(columns, row, strict=True)})
        yield cache[row]
    yield b"]}}"


def commitment(rows, columns):
    digest = hashlib.sha256()
    size = 0
    for piece in encoded(rows, columns):
        digest.update(piece)
        size += len(piece)
    return size, digest.hexdigest()
