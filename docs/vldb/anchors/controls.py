"""Typed generated controls over a tiny graph, evaluated by the native terminal consumer."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from . import comparison, fixture, scope, terms, trials
from audit_pack import require
from factor_compressed_receipts import read
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from prepare import digest


@dataclass(frozen=True)
class Control:
    label: str
    request: scope.Case
    signature: dict


def case(label, names, body, rows, *, prefix="SELECT *", family="eligible"):
    columns = tuple(names.split())
    bag = [dict(zip(columns, row, strict=True)) for row in rows]
    raw = (prefix + " WHERE { " + body + " }").encode()
    order = tuple(sorted(columns))
    expected = terms.normalized(order, bag)
    require(expected["status"] in ("typed", "renamed"), "cannot check this generated graph")
    return Control(label, scope.Case(raw, order, family, len(bag), None), expected)


def generated():
    axis = "?x <urn:prefix>/<urn:q>* <urn:t>"
    other = axis.replace("?x", "?y")
    pair = axis + " . " + other
    uri = fixture.uri
    roots = [uri(k) for k in "rrs"]
    both = list(product(roots, repeat=2))
    leaves = fixture.leaf_bag()
    require(leaves[0][1]["value"] == "01" and len(leaves) == 8, "changed lexical fixture")
    yield case("parallel", "x y", pair, both)
    yield case("positive", "x y", pair.replace("*", "+"), both)
    yield case("unknown_step", "x y", axis.replace("<urn:q>", "<urn:none>") + " . " + other,
               product([uri("s")], roots))
    yield case("empty", "x y", pair.replace("<urn:q>*", "<urn:none>+"), [])
    yield case("late_empty", "x y a", pair + " . ?y <urn:q> ?a", [])
    yield case("reverse_prefix", "x y", axis + " . ?y ^<urn:q>/<urn:q>* <urn:t>",
               product(roots, [uri(k) for k in "nttn"]))
    rev = "?y <urn:q>/(^<urn:q>)+ <urn:m>"
    yield case("reverse_closure", "x y", axis + " . " + rev, product(roots, [uri(k) for k in "mmnt"]))
    yield case("reverse_guard", "x y", axis + " . " + rev + " . <urn:r> <urn:prefix> ?y",
               product(roots, [uri(k) for k in "mmn"]))
    yield case("reverse_leaf", "x y z", axis + " . " + rev + " . ?z <urn:prefix> ?y",
               ((x, uri(y), uri(z)) for x in roots for y, z in zip("mmnt", "rrrs", strict=True)))
    lit = '"1"^^<' + fixture.INTEGER + '>'
    yield case("literal_anchor", "x y", axis + " . ?y <urn:leaf>/<urn:q>* " + lit,
               product(roots, [uri("r")]))
    guard = " . ?x <urn:leaf> " + lit
    yield case("repeat_guard", "x y", pair + guard * 2, product(roots[:2], roots))
    yield case("one_leaf", "x a y", pair + " . ?x <urn:leaf> ?a", ([*row, y] for row in leaves for y in roots))
    yield case("cross_leaves", "x a y b", pair + " . ?x <urn:leaf> ?a . ?y <urn:leaf> ?b",
               ([*left, *right] for left, right in product(leaves, repeat=2)))
    local = {"urn:r": [a for x, a in leaves[:3]], "urn:s": [a for x, a in leaves[-2:]]}
    yield case("same_predicate", "x y a b", pair + " . ?x <urn:leaf> ?a . ?x <urn:leaf> ?b",
               ((x, y, a, b) for x, y in both for a, b in product(local[x["value"]], repeat=2)))
    for n in (3, 4):
        names = "xyzv"[:n]
        body = " . ".join(axis.replace("?x", "?" + name) for name in names)
        yield case(f"roots_{n}", " ".join(names), body, product(roots, repeat=n))
    yield case("shared", "x y a", pair + " . ?x <urn:leaf> ?a . ?y <urn:leaf> ?a",
               ((x, y, a) for (x, a), (y, b) in product(leaves, repeat=2) if a == b), family="control")
    yield case("filter", "x y", pair + " FILTER (?x != ?y)", ((x, y) for x, y in both if x != y), family="control")
    yield case("same_name", "x", axis + " . " + axis, ((x,) for x, y in both if x == y), family="control")
    yield case("distinct", "x y", pair, product(roots[1:], repeat=2), prefix="SELECT DISTINCT *", family="control")
    yield case("bindings", "x y", pair + " VALUES ?x { <urn:s> }", product(roots[-1:], roots), family="control")
    yield case("exists", "x y", pair + " FILTER EXISTS { ?x <urn:prefix> <urn:m> }",
               product(roots[:2], roots), family="control")


def capture(private, worker, loader, revision):
    private.mkdir(mode=0o700)
    stamp = release(worker, "wdbench-ids", revision)
    items = list(generated())
    require(len({c.request.query for c in items}) == len(items), "repeated question")
    meter = Meter()
    with build(loader, fixture.graph()) as (graph, desc), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (mode, job) in enumerate(scope.order([c.request for c in items])):
            folder = private / f"{i:03}"
            record = attempt(worker / "wdbench-ids", graph, folder, mode, job, meter, pool,
                             count=desc["triples"], configure_worker=trials.settings)
            write(folder / "raw.json", record)
    require(stamp == release(worker, "wdbench-ids", revision), "worker changed")
    write(private / "source.json", dict(worker=stamp, graph=desc["graph"], triples=desc["triples"],
                                       loader=desc["loader"]))


def replay(private, *, collect=None):
    items = list(generated())
    questions = {c.request.query: c for c in items}
    for c in items:
        if c.request.family == "eligible":
            questions[scope.mirror(c.request.query)] = c
    answers = []
    for i, (mode, job) in enumerate(scope.order([c.request for c in items])):
        folder = private / f"{i:03}"
        control = questions[job.query]
        row = comparison.score(folder, read(folder / "raw.json"), job, mode, control.signature)
        expect = "accepted" if mode == "product" and job.family == "eligible" else "ordinary"
        result = "scalar" if job.scalar else "hdt_" + control.signature["status"]
        answers.append(dict(label=control.label, consumer="count" if job.scalar else "select", mode=mode,
                            status=row["status"], route=row["route"], work=row["work"],
                            verified=row["check"] == result and row["route"] == expect,
                            evidence=row["check"].removeprefix("hdt_")))
    if collect is not None:
        collect.extend(answers)
    return dict(source=read(private / "source.json"), cases=len(items), attempts=len(answers),
                query_set=digest(encoded([digest(q) for q in questions])),
                oracle=digest(encoded([c.signature for c in items])), signed=digest(encoded(answers)),
                verified=sum(a["verified"] for a in answers), failures=[a for a in answers if not a["verified"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("private", "output", "worker", "loader"):
        parser.add_argument(field, type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    capture(args.private, args.worker, args.loader, args.revision)
    write(args.output, replay(args.private))
