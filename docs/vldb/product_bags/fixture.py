"""Small independent HDT checks including wide products, identity and recovery."""

import argparse
from itertools import product
from pathlib import Path
from types import SimpleNamespace

from ..anchors import fixture, packet, runner
from ..cardinality import java
from . import blanks, reference, wire
from .partition import require
from factor_diagnostic import encoded, write
from prepare import digest

GRAPH = (
    fixture.graph()
    + b"""<urn:u> <urn:plain> _:a .
<urn:u> <urn:plain> _:b .
<urn:v> <urn:plain> _:b .
<urn:v> <urn:plain> _:c .
"""
)
PREFIX = "?x1 <urn:prefix>/<urn:q>* <urn:t>"
ONE = "<urn:u> <urn:plain> ?x2"
TWO = "<urn:v> <urn:plain> ?x3"


def cases():
    axis = [fixture.uri(c) for c in "rrs"]
    a, b, c = [dict(type="bnode", value=label) for label in "abc"]
    both = [*product(axis, (a, b), (b, c))]
    yield [PREFIX, ONE, TWO], 3, both
    yield [TWO, ONE, PREFIX.replace("*", "+")], 3, both
    yield [PREFIX, ONE, ONE], 2, [*product(axis, (a, b))]
    yield [PREFIX, ONE, TWO.replace("x3", "x2")], 2, [*product(axis, (b,))]
    yield [PREFIX, ONE.replace("urn:u", "urn:absent")], 2, []
    yield (
        [PREFIX, ONE, "?x1 <urn:leaf> ?x3"],
        3,
        [(x, y, z) for x, z in fixture.leaf_bag() for y in (a, b)],
    )
    # 3^7 bindings exceed the earlier ceiling. 3^8 times 2^4 exceeds this one.
    paths = [PREFIX.replace("x1", f"x{i + 1}") for i in range(8)]
    yield paths[:7], 7, product(axis, repeat=7)
    yield paths + [ONE.replace("x2", f"x{i}") for i in range(9, 13)], 12, None
    yield [PREFIX, ONE], 2, [*product(axis, (a, b))]


def sample():
    jobs, expected = {}, []
    for i, (body, width, rows) in enumerate(cases()):
        names = sorted(f"x{j + 1}" for j in range(width))
        query = ("SELECT * WHERE { " + " . ".join(body) + " }").encode("ascii")
        jobs[i] = SimpleNamespace(variables=names, query=query)
        expected.append(
            {"status": "rows"}
            if rows is None
            else blanks.normalize(names, (dict(zip(names, row, strict=True)) for row in rows))
        )
    return jobs, expected


def overwide(jobs):
    """Reconstruct the original failed syntax-only input, with 33 terms including projection markers."""
    jobs = dict(jobs)
    paths = [PREFIX.replace("x1", f"x{i + 1}") for i in range(11)]
    jobs[len(jobs) - 2] = SimpleNamespace(
        variables=sorted(f"x{i + 1}" for i in range(11)),
        query=("SELECT * WHERE { " + " . ".join(paths) + " }").encode(),
    )
    data = packet.packet(jobs)
    require(
        digest(data) == "9d228105b8dae099e785a23924c4c44394711af58dcf4deb62ca1a36b660ea7a",
        "changed first fixture",
    )
    return data


def replay_width(folder, runtime, jobs):
    try:
        java.execute(folder, "first_syntax", [*runtime, "HdtBindings"], overwide(jobs))
    except ValueError:
        raw = (folder / "first_syntax.err").read_bytes()
        require(
            digest(raw) == "8310fa6075fa64fb26b26aee64b2c6ebe25e889b2050ce603ef1d9de37182316",
            "unrecognized Java error",
        )
        return
    raise ValueError("first syntax now accepted")


def run(tool, folder):
    folder.mkdir(mode=0o700)
    runtime = reference.compile_runner(tool, folder)
    nt, hdt = folder / "fixture.nt", folder / "fixture.hdt"
    nt.write_bytes(GRAPH)
    java.execute(folder, "dataset", [*runtime, "TinyHdt", nt, hdt])
    jobs, expected = sample()
    replay_width(folder, runtime, jobs)
    syntax = runner.syntax(folder, runtime, jobs)
    raw = java.execute(
        folder,
        "typed",
        [*runtime, "HdtBindings", hdt, str(len(GRAPH.splitlines())), "fixture"],
        packet.packet(jobs),
    )
    graph, answers = wire.decode(raw, [job.variables for job in jobs.values()])
    results = [{k: v for k, v in answer.items() if k != "work"} for answer in answers]
    require(results == expected, "wrong synthetic bags")
    return dict(
        graph=graph,
        adapter=digest(reference.transform()),
        queries=digest(packet.packet(jobs)),
        syntax=syntax,
        data=digest(GRAPH),
        normalized=digest(encoded(results)),
        cases=len(results),
        sizes=[r.get("rows") for r in results],
        statuses=[r["status"] for r in results],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tool", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, run(args.tool, args.private))
