"""Separate synthetic typed-bag comparison, with a lossless companion to the lexical fixture."""
from collections import Counter
from hashlib import sha256
import json
import re

from . import volume_cases
from .capture import canonical
from audit_pack import require
from prepare import digest

VERSION = "0.5.13"


def term(x):
    value = str(x)
    return "_:only" if value.startswith("_:") else value


def key(names, rows):
    require(len(names) == len(set(names)) and all(set(names) == row.keys() for row in rows),
            "unexpected unbound term")
    require(len({str(x) for row in rows for x in row.values() if str(x).startswith("_:")}) <= 1,
            "multiple blank terms")
    bindings = sorted([term(row[v]) for v in names] for row in rows)
    return dict(rows=len(bindings), sha256=digest(canonical([names, bindings])))


def compare(ox, suite):
    db, cases = volume_cases.bags(suite)
    raw = "".join(" ".join(t) + " .\n" for t in db).encode()
    store = ox.Store()
    store.load(input=raw, format=ox.RdfFormat.N_TRIPLES)
    loaded = [(str(q.subject), str(q.predicate), str(q.object)) for q in store]
    for graph in (db, loaded):
        require(len({x for t in graph for x in t if x.startswith("_:")}) <= 1,
                "blank labels require a real graph isomorphism test")
    source = sorted([term(x) for x in t] for t in db)
    observed = sorted([term(x) for x in t] for t in loaded)
    outcomes = Counter()
    differences = []
    accumulator = sha256()
    for i, (query, answers) in enumerate(cases):
        variables = sorted(set(re.findall(r"\?[a-zA-Z][a-zA-Z0-9_]*", query)))
        expected = key(variables, answers)
        actual = None
        try:
            result = store.query(query)
            names = [str(v) for v in result.variables]
            rows = [dict(zip(names, row, strict=True)) for row in result]
            actual = key(sorted(names), rows)
            status = "match" if expected == actual else "different"
        except Exception as exc:
            status = type(exc).__name__
        record = dict(i=i, query_sha256=digest(query.encode()), status=status, expected=expected, peer=actual)
        accumulator.update(canonical(record))
        outcomes[status] += 1
        if status != "match":
            differences.append(record)
    return dict(source_sha256=digest(raw), input_triples=len(db), loaded_triples=len(store),
                graph_equal=source == observed, loaded_sha256=digest(canonical(observed)),
                cases=len(cases), statuses=outcomes, records_sha256=accumulator.hexdigest(), differences=differences)


if __name__ == "__main__":
    import pyoxigraph as ox

    require(ox.__version__ == VERSION, "different peer")
    print(json.dumps(dict(version=VERSION, results={suite: compare(ox, suite) for suite in volume_cases.SUITES}),
                     sort_keys=True, indent=2))
