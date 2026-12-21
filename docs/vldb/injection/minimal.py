"""Reduced examples on an empty graph, isolated from the earlier compatibility matrix."""
import argparse
import json
from pathlib import Path

from . import matrix_arq, matrix_probe, mutations
from ..cardinality.volume_peer import VERSION
from ..cardinality.volume_packet import json_term
from audit_pack import require
from prepare import digest


def witnesses():
    a, b, c = "<urn:a>", "<urn:b>", "<urn:c>"
    x, y = f"VALUES ?x {{ {a} }}", f"VALUES ?y {{ {b} }}"
    unbound = "VALUES ?x { UNDEF }"
    hole = f"VALUES (?x ?y) {{ (UNDEF {b}) }}"
    conflict = f"VALUES ?x {{ {c} }}"
    single = dict(x=a, y=b)
    yield "duplicate", f"VALUES ?x {{ {a} {a} }} {{ SELECT DISTINCT ?y WHERE {{ {y} }} }}", "xy", [single, single]
    yield "optional", f"{x} {{ {hole} OPTIONAL {{ {conflict} }} }}", "xy", []
    yield "filter", f"{x} {{ {unbound} FILTER(!BOUND(?x)) }}", "x", [dict(x=a)]
    yield "bind", f"{x} OPTIONAL {{ {hole} BIND(IF(BOUND(?x), {a}, {c}) AS ?z) }}", "xyz", [dict(z=c, **single)]
    yield "flat", f"{x} {hole} OPTIONAL {{ {conflict} }}", "xy", [single]
    yield "outer-filter", f"{x} {unbound} FILTER(!BOUND(?x))", "x", []


def queries():
    for label, body, names, rows in witnesses():
        text = "SELECT " + " ".join("?" + c for c in names) + " WHERE { " + body + " }"
        bindings = [{k: json_term(v) for k, v in row.items()} for row in rows]
        yield f"empty/test/{label}/bag", text, dict(head=dict(vars=list(names)), results=dict(bindings=bindings))


def run(tool, work):
    items = list(queries())
    trials = {name: matrix_probe.tally(frames)
              for name, frames in matrix_arq.evaluate(tool, work, 0, b"", items)}
    return dict(graph_sha256=digest(b""), dependency=matrix_arq.java.PIN,
                queries=items, trials=trials)


def compare(work, cli):
    work.mkdir()
    path = work / "empty.nt"
    path.write_bytes(b"")
    items = list(queries())
    if cli:
        control = dict(binary=digest(cli.read_bytes()))
        replies = (mutations.native(cli, path, q) for _, q, _ in items)
    else:
        import pyoxigraph as ox
        require(ox.__version__ == VERSION, "unexpected PyOxigraph")
        control = dict(oxigraph=VERSION)
        store = ox.Store()
        replies = (("ok", store.query(q).serialize(format=ox.QueryResultsFormat.JSON), None)
                   for _, q, _ in items)
    frames = {item[0]: matrix_probe.observe(item, *reply)
              for item, reply in zip(items, replies, strict=True)}
    return dict(control=control, results=matrix_probe.tally(frames))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path, nargs="?")
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--binary", type=Path)
    options = parser.parse_args()
    if options.tool and options.binary:
        parser.error("supply just one evaluator")
    result = run(options.tool, options.scratch) if options.tool else compare(options.scratch, options.binary)
    print(json.dumps(result, indent=2, sort_keys=True))
