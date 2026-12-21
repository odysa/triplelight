"""Scope when a right-side BIND must allocate a fresh term. Compare only typed counts."""
import argparse
import json
from pathlib import Path

from docs.vldb.injection import matrix_arq, matrix_probe, mutations
from docs.vldb.cardinality.capture import canonical
from docs.vldb.cardinality.volume_packet import INTEGER, json_term
from docs.vldb.cardinality.volume_peer import VERSION
from audit_pack import require
from prepare import digest


def patterns(expr):
    two = "VALUES ?x { <urn:a> <urn:b> }"
    same = "VALUES ?x { <urn:a> <urn:a> }"
    rows = "VALUES ?y { <urn:c> <urn:d> }"
    bind = f"BIND({expr} AS ?u)"
    for label, op in (("join", ""), ("optional", "OPTIONAL")):
        yield label + "/duplicate", f"{same} {op} {{ {bind} }}", 1
        yield label + "/distinct", f"{two} {op} {{ {bind} }}", 1
        yield label + "/two", f"{two} {op} {{ {rows} {bind} }}", 2
        yield label + "/empty", f"{two} {op} {{ VALUES ?y {{}} {bind} }}", 0
        yield label + "/project", f"{two} {op} {{ SELECT ?u WHERE {{ {bind} }} }}", 1
    yield "control/flat", two + " " + bind, 2
    yield "control/reverse", f"{{ {bind} }} {two}", 1


def queries():
    for label, expr in (("uuid", "UUID()"), ("string", "STRUUID()"), ("blank", "BNODE()"),
                        ("label", 'BNODE("k")')):
        for name, body, count in patterns(expr):
            query = "SELECT (COUNT(DISTINCT ?u) AS ?n) WHERE { " + body + " }"
            answer = {"n": json_term(f'"{count}"^^<{INTEGER}>')}
            yield f"{label}/{name}/count", query, dict(head=dict(vars=["n"]), results=dict(bindings=[answer]))


def run(tool, work, binaries):
    import pyoxigraph as ox
    require(ox.__version__ == VERSION, "unexpected PyOxigraph")
    items = list(queries())
    methods = dict(matrix_arq.evaluate(tool, work, 0, b"", items))
    store = ox.Store()
    methods["oxigraph"] = {}
    for record in items:
        body = store.query(record[1]).serialize(format=ox.QueryResultsFormat.JSON)
        methods["oxigraph"][record[0]] = matrix_probe.observe(record, "ok", body, None)
    controls = {}
    for i, cli in enumerate(binaries):
        label = "native" + str(i)
        controls[label] = digest(cli.read_bytes())
        methods[label] = {record[0]: matrix_probe.observe(record, *mutations.native(cli, work / "matrix.nt", record[1]))
                          for record in items}
    answers = {name: matrix_probe.tally(rows) for name, rows in methods.items()}
    for name, row in answers.items():
        require(matrix_probe.archives(row, items) == methods[name], "incomplete typed reconstruction")
    return dict(queries=items, queries_sha256=digest(canonical(items)), dependency=matrix_arq.java.PIN,
                source=digest(matrix_arq.SOURCE.read_bytes()), oxigraph=VERSION, binaries=controls, results=answers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("binaries", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(run(args.tool, args.scratch, [p.resolve() for p in args.binaries]), sort_keys=True, indent=2))
