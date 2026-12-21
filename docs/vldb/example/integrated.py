"""Replay the paper's own counts through the command-line disk reader.

Keep activation separate from numerical correctness. A query may use an
exact fallback even when the environment requests a weighted product.
"""

from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from bench.vldb.system.system_plan import ACCESS, COMPACT
from ..role_costs import require
from .aliases import aliases
from .check import read_fixture

HERE = Path(__file__).parent
SOURCE = "e20578610b791464a1dbba7b419ff9c5f35d0c80"
REGISTRATION = HERE / "registration.json"
ORDER = ["--build-external", "--orders=4", "--parallel-load=1", "--build-memory-mb=128"]
LAYOUTS = {"ordinary": {}, "shared": COMPACT}
PRODUCT = dict(TL_CRJ="meeting", TL_CRJ_FACTOR="contact-recover", TL_CRJ_SWEEP="row",
               TL_FACTOR_COUNT="factor", TL_CRJ_FRAME="carry", TL_CRJ_FRONTIER="ordered")
POLICIES = {"ordinary": {}, "cursor": PRODUCT | dict(TL_REPR_INTERSECT="cursor"),
            "packed": PRODUCT | ACCESS}
LOGS = dict(decisions="TL_REPR_LOG", paths="TL_CRJ_LOG", products="TL_CRJ_FACTOR_LOG",
            events="TL_CRJ_TRACE", factors="TL_CRJ_TRACE_FACTORS")


def checksum(value):
    return sha256(value).hexdigest()


def graphs():
    triples = read_fixture()
    expanded = {(a, p, b) for s, p, t in triples for a in aliases(s) for b in aliases(t)}
    data = "".join(f"<urn:{s}> <urn:{p}> <urn:{t}> .\n" for s, p, t in sorted(expanded))
    original = (HERE / "graph.nt").read_bytes()
    return {"original": (original, triples), "aliases": (data.encode(), expanded)}


def tasks(triples):
    """Independent fixed point plus explicit local witnesses."""
    graph = {(x, y) for x, p, y in triples if p == "edge"}
    paths = set(graph)
    while True:
        new = {(a, c) for a, b in paths for y, c in graph if y == b} - paths
        if not new:
            break
        paths |= new

    def has(key):
        return {x for x, p, value in triples if p == key and value == p.upper()}

    def around(x, name):
        return {y for s, p, y in triples if x == s and p == name}

    limited = has("a") & has("b") & has("c")
    targets = has("d")
    simple = sorted(paths & set(product(limited, targets)))
    unary = sorted(paths & set(product(has("a"), targets)))
    weighted = sorted((s, t, l, r) for s, t in simple
                      for l in around(s, "left") for r in around(t, "right"))
    shared = sorted((s, t, v) for s, t in simple for v in around(s, "edge") if (v, t) in graph)
    base = (HERE / "weighted.rq").read_text()
    full = base.splitlines(keepends=True)
    restricted = "".join(full[:5] + full[7:])
    one = "".join(full[:2] + full[4:5] + full[7:])
    witness = "  ?s <urn:edge> ?via .\n  ?via <urn:edge> ?t .\n"
    coupled = "".join(full[:5] + [witness] + full[7:])
    return {"weighted": (base, weighted), "restricted": (restricted, simple),
            "unary": (one, unary), "coupled": (coupled, shared)}


def registration():
    rows = {}
    for name, (data, triples) in graphs().items():
        cases = {}
        for key, (query, answers) in tasks(triples).items():
            text = json.dumps(answers, separators=(",", ":")).encode()
            cases[key] = dict(count=len(answers), witnesses=checksum(text), query=checksum(query.encode()))
        rows[name] = dict(input=checksum(data), size=len(triples), queries=cases)
    return dict(source=SOURCE, layouts=LAYOUTS, order=ORDER, policies=POLICIES,
                logs=LOGS, rows=rows, workers=1)


def as_json(value):
    return json.dumps(value, sort_keys=True, indent=2)


if __name__ == "__main__":
    print(as_json(registration()))
