"""Separate controls for each right bag with ARQ optimization and evaluator switches."""
import argparse
import json
from pathlib import Path

from . import matrix, matrix_probe
from ..cardinality import java, volume_arq
from ..cardinality.capture import canonical
from ..cardinality.volume_packet import json_term
from audit_pack import parse, require
from prepare import digest

SOURCE = Path(__file__).with_name("MatrixArq.java")
SETTINGS = ("default", "disabled", "index-off", "reference")


def local():
    for name, body, rows in matrix.operands():
        cols = ["x", "y"] + (["z"] if "?z" in body else [])
        bindings = [{k: json_term(v) for k, v in row.items()} for row in rows]
        query = "SELECT " + " ".join("?" + c for c in cols) + " WHERE { { " + body + " } }"
        yield f"unit/alone/{name}/bag", query, dict(head=dict(vars=cols), results=dict(bindings=bindings))


def evaluate(tool, work, triples, graph_bytes, items):
    work.mkdir()
    runtime = volume_arq.compile_memory(tool, work)
    java.execute(work, "switches", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                    "--release", "17", "-cp", runtime[-1], "-d", work / "classes", SOURCE])
    graph = work / "matrix.nt"
    graph.write_bytes(graph_bytes)
    payload = "".join(q + "\n" for _, q, _ in items).encode()
    for mode in SETTINGS:
        raw = java.execute(work, mode, [*runtime, "MatrixArq", mode, graph], payload, timeout=120)
        replies = volume_arq.wire(raw, triples, len(items), model=True)
        rows = {record[0]: matrix_probe.observe(record, *reply) for record, reply in zip(items, replies, strict=True)}
        (work / f"{mode}-series.json").write_bytes(canonical(rows))
        yield mode, rows


def run(tool, work):
    meta = matrix_probe.PLAN.read_bytes()
    require(digest(meta) == matrix_probe.PIN and parse(meta) == matrix.manifest(), "changed scope controls")
    items = [*local(), *matrix.packet()]
    results = {}
    for mode, rows in evaluate(tool, work, len(matrix.GRAPH), matrix.GRAPH_BYTES, items):
        results[mode] = {}
        for name, panel in (("alone", list(local())), ("full", matrix.packet())):
            segment = {key: rows[key] for key, _, _ in panel}
            output = matrix_probe.tally(segment)
            require(matrix_probe.archives(output, panel) == segment, "reconstruction failure")
            results[mode][name] = output
    return dict(plan=matrix_probe.PIN, dependency=java.PIN, evaluator=digest(SOURCE.read_bytes()),
                local=digest(canonical(matrix.expected(list(local())))), results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("scratch", type=Path)
    options = parser.parse_args()
    print(json.dumps(run(options.tool, options.scratch), indent=2, sort_keys=True))
