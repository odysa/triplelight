"""Check the independent training oracle with a second SPARQL implementation.

Run with uv run --isolated --with pyoxigraph==0.5.13 python -B bench/vldb/system/check_oxigraph.py.
The output stream records all typed bags, including errors. See oxigraph.md.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import fixtures
from run_queries import canonical


SIZES = (1, 9, 23, 257)


def check(ox, root, manifest):
    """Load emitted RDF and submit exactly the SPARQL text given to TripleLight."""
    graph = root / "graph.nt"
    label = dict(engine="pyoxigraph", version=ox.__version__, family=manifest["family"],
                 n=manifest["size"], triples=manifest["triples"], graph_sha256=manifest["graph_sha256"])
    problem = None
    try:
        if sha256(graph.read_bytes()).hexdigest() != label["graph_sha256"]:
            raise ValueError("graph digest changed")
        db = ox.Store()
        db.load(path=graph, format=ox.RdfFormat.N_TRIPLES)
        if len(db) != label["triples"]:
            raise ValueError("graph size changed")
    except Exception as error:
        problem = type(error).__name__
    for case in manifest["cases"]:
        output = dict(label, id=case["id"], query_sha256=case["query_sha256"], expected=case["typed"])
        if problem:
            yield dict(output, status="load_error", reason=problem)
            continue
        try:
            query = (root / "queries" / (case["id"] + ".rq")).read_bytes()
            if sha256(query).hexdigest() != output["query_sha256"]:
                yield dict(output, status="query_changed")
                continue
            result = db.query(query.decode()).serialize(format=ox.QueryResultsFormat.JSON)
            answer = canonical(result, ordered=False)
        except Exception as error:
            yield dict(output, status="query_error", reason=type(error).__name__)
            continue
        yield dict(output, actual=answer, status="ok" if answer == case["typed"] else "mismatch")


def main():
    import pyoxigraph as ox

    total = rows = errors = 0
    with TemporaryDirectory() as work:
        for family in fixtures.TRAIN_FAMILIES:
            for size in SIZES:
                root = Path(work) / f"{family}-{size}"
                for record in check(ox, root, fixtures.generate(root, family, size)):
                    print(json.dumps(record, sort_keys=True), flush=True)
                    total += 1
                    errors += int(record["status"] != "ok")
                    rows += record.get("actual", [0])[0]
    print(json.dumps(dict(requests=total, rows=rows, errors=errors)), file=sys.stderr)
    if errors or total != 9 * len(fixtures.TRAIN_FAMILIES) * len(SIZES):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
