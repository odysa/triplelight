"""Resolve complete RDF terms and compare full projected multisets."""

from base64 import b64decode
from collections import defaultdict
import json

from ..cardinality import java, volume_io
from audit_pack import require
from bench.vldb.run_queries import canonical


def term(wire):
    tag, *parts = wire.split(",")
    value, *labels = [b64decode(code, validate=True).decode("utf8") for code in parts]
    if tag in ("B", "U"):
        require(not labels and value, "invalid identifier")
        return dict(type="bnode" if tag == "B" else "uri", value=value)
    require(tag == "L", "unexpected token")
    lang, datatype = labels
    node = dict(type="literal", value=value)
    if lang:
        node["xml:lang"] = lang
    elif datatype and datatype != "http://www.w3.org/2001/XMLSchema#string":
        node["datatype"] = datatype
    return node


def normalized(names, rows):
    """Canonicalize each blank node's bag when rows never link distinct blanks."""
    pieces = defaultdict(list)
    cells = 0
    for row in rows:
        require(row.keys() == set(names), "missing projected column")
        blank = {v["value"] for v in row.values() if v["type"] == "bnode"}
        if not blank:
            continue
        if len(blank) > 1:
            return dict(status="linked_blanks", rows=len(rows))
        key, = blank
        local = [None if row[k]["type"] == "bnode" else row[k] for k in names]
        cells += local.count(None)
        pieces[key].append(json.dumps(local, sort_keys=True))
    # Equal signatures contribute identical groups under either ordering.
    ids = {k: f"b{i}" for i, k in enumerate(sorted(pieces, key=lambda k: sorted(pieces[k])))}
    changed = [{k: dict(v, value=ids[v["value"]]) if v["type"] == "bnode" else v
                for k, v in row.items()} for row in rows]
    body = dict(head=dict(vars=names), results=dict(bindings=changed))
    n, sha = canonical(json.dumps(body), ordered=False)
    unique = len({json.dumps(r, sort_keys=True) for r in changed})
    return dict(status="renamed" if ids else "typed", rows=n, sha256=sha, blanks=len(ids),
                blank_cells=cells, distinct=unique)


def decode(raw, layout):
    lines = iter(raw.decode("ascii").splitlines())
    require(raw.endswith(b"\n"), "truncated typed transcript")
    header, *values = next(lines).split()
    fields = ("triples", "subjects", "predicates", "objects", "shared")
    graph = dict(zip(fields, map(java.numeric, values), strict=True))
    require(header == "H" and 0 <= graph["shared"] <= min(graph["subjects"], graph["objects"])
            and 0 < graph["subjects"] <= graph["triples"] and 0 < graph["objects"] <= graph["triples"]
            and graph["predicates"] > 0, "wrong graph metadata")
    results = []
    for i, names in enumerate(layout):
        tag, index, status, value, *metrics = next(lines).split()
        require(tag == "A" and index == str(i) and len(names) == len(set(names)) > 0, "assignment drift")
        work = volume_io.performance(metrics, status)
        if status != "complete":
            require(status in volume_io.REVISIT | {"rows", "bytes", "window", "terms", "frontier"} and value == "-",
                    "unknown refusal or partial answer")
            results.append(dict(status=status, work=work))
            continue
        count = java.numeric(value)
        require(count <= 2048, "over-limit bag")
        rows = []
        for _ in range(count):
            entry, *tokens = next(lines).split()
            require(entry == "R", "missing typed row")
            rows.append(dict(zip(names, map(term, tokens), strict=True)))
        results.append(dict(normalized(names, rows), work=work))
    require(next(lines) == f"E {len(layout)}" and next(lines, None) is None, "incomplete typed run")
    return graph, results
