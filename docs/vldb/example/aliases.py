"""Extend the paper's query by duplicating three RDF terms without duplicating triples."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bench.vldb.crj.oracle import graph
from ..role_alias_fixture import run
from ..role_arrays import ROW
from ..role_costs import require
from ..role_prefixes import Mask, Projection, costs
from .check import read_fixture


def aliases(term):
    return (term, term + "a") if term in {"s1", "t2", "h"} else (term,)


def variant():
    expanded = {(a, p, b) for s, p, o in read_fixture()
                for a in aliases(s) for b in aliases(o)}
    names = sorted({x for row in expanded for x in row})
    rank = {name: i for i, name in enumerate(names)}
    rows = sorted((rank[s], rank[p], rank[t]) for s, p, t in expanded)

    def endpoints(filters, witness):
        allowed = set.intersection(*({s for s, p, o in rows
                                      if p == rank[f] and o == rank[f.upper()]}
                                     for f in filters))
        return [(s, t) for s, p, t in rows if s in allowed and p == rank[witness]]

    return rows, rank["edge"], endpoints("abc", "left"), endpoints("d", "right")


def verify(rows, predicate, sources, targets):
    """Enumerate witnesses on the full graph, then fold the same query on both roles."""
    edges = {(s, o) for s, p, o in rows if p == predicate}
    paths = set(edges)
    while True:
        more = {(s, t) for s, x in paths for y, t in edges if x == y} - paths
        if not more:
            break
        paths.update(more)
    bindings = [(s, left, t, r) for s, left in sources for t, r in targets]
    result = [b for b in bindings if (b[0], b[2]) in paths]
    pairs = list(dict.fromkeys((s, t) for s, _, t, _ in bindings))
    require((len(rows), len(bindings), len(pairs), len(result)) == (39, 25, 9, 23),
            "unexpected term-level counts")
    nodes = {x for s, _, o in rows for x in (s, o)}
    relation = graph.Graph(nodes, sorted(edges))
    raw = graph.offline(relation, pairs, True, False)
    require(raw.decisions == {k: k in paths for k in pairs}, "wrong raw verdict")
    require(costs(raw.meeting) == (17, 30), "wrong raw costs")
    attributes = [(s, p, o) for s, p, o in rows if p != predicate]
    left = {s: sum(x == s for x, _ in sources) for s, _ in sources}
    right = {t: sum(x == t for x, _ in targets) for t, _ in targets}
    for policy, expected in (("charge", (8, 14)), ("global", (7, 12))):
        model = Projection(relation, pairs, other_predicates=attributes, literal=True,
                           mask=Mask(continuation=policy))
        core = {(model.source[s], p, model.target[t]) for s, p, t in rows}
        restored = {(s, p, t) for a, p, b in core for s in nodes if model.source[s] == a
                    for t in nodes if model.target[t] == b}
        require(len(core) == 24 and restored == set(rows), "noninvertible role grouping")
        require(len(model.certs) == 4 and model.answers == raw.decisions, "wrong class verdicts")
        require(model.folded_count(left, right) == len(result), "wrong fold")
        require(costs(model.certs) == expected, "wrong masked costs")


def native(binary, rows, predicate, sources, targets):
    """Supply one entry per private witness, preserving duplicate endpoint IDs."""
    with TemporaryDirectory() as tmp:
        file, image, job = (Path(tmp) / s for s in ("rows", "image", "job"))
        file.write_bytes(b"".join(ROW.pack(*r) for r in rows))
        run(binary, "G-role", "build", file, image)
        events = {"Raw": (9, 30), "Marks": (4, 12), "Stream": (4, 12)}
        for name, (pairs, count) in events.items():
            request = dict(predicate=predicate, left=[[s, 1] for s, _ in sources],
                           right=[[t, 1] for t, _ in targets], star=False, projection=name,
                           policy="Meeting", positions=True, mask_words=4096,
                           owner_keys=4096, records=4096)
            job.write_text(json.dumps(request))
            answer = run(binary, "G-role", "reach", image, job)
            require(answer["mass"] == "23" and answer["search"]["pairs"] == pairs,
                    "incorrect trial mass or product")
            require(sum(answer["search"]["events"]) == count, "unexpected trial costs")


if __name__ == "__main__":
    fixture = variant()
    verify(*fixture)
    print("39 triples, 24 representatives. 25 candidates, 23 qualifying bindings.")
    print("Minimum / paired events: 17 / 30 raw, 8 / 14 charge, 7 / 12 global.")
    for path in sys.argv[1:]:
        native(Path(path).resolve(), *fixture)
        print("Raw, Marks and Stream agreed on the trial binary.")
