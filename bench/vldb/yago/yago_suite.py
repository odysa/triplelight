"""Bind the direct graph equations to the external reference journals and freeze targets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from yago_cases import cases, encoded, template
from yago_graph import OX, SCALES
from yago_reference import HEAP, TIMEOUT, digest
from reference import ARQ
from yago_oracle import Graph
from yago_source import require

METHOD = "direct graph equations confirmed by at least one of ARQ or PyOxigraph"
VERSION = "yago-equations-v1"
ENGINES = ("arq", "ox")


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def valid_signature(value):
    return (isinstance(value, list) and len(value) == 2 and type(value[0]) is int and
            value[0] >= 0 and valid_hash(value[1]))


def external(path, engine, graph, queries_sha, probes=None):
    queries = cases() if probes is None else probes
    header, *rows = map(json.loads, path.read_bytes().splitlines())
    require((header["nt"], header["triples"], header["queries_sha256"], header["engine"]) ==
            (graph["sha256"], graph["triples"], queries_sha, engine), "wrong reference input")
    meta = header["metadata"]
    require((meta["arq"], meta["pyoxigraph"], meta["timeout"], header["supervisor_seconds"]) ==
            (ARQ, OX, TIMEOUT, TIMEOUT + 2) and meta["jvm"] == [HEAP, "-XX:ActiveProcessorCount=1"],
            "wrong reference policy")
    require(len(rows) == len(queries), "incomplete reference")
    for (name, query), row in zip(queries.items(), rows):
        require(template(name, query).items() <= row.items(), "wrong reference order or query")
        if row["status"] == "ok":
            require(valid_signature(row["typed"]) and valid_hash(row["body_sha256"]), "invalid reference")
        else:
            require("typed" not in row and row["status"], "unverified reference answer")
    return {row["label"]: row for row in rows}


def reconcile(directory, graph, answers, *, probes=None):
    queries = cases() if probes is None else probes
    frozen = encoded(queries)
    require((directory / "queries.json").read_bytes() == frozen, "wrong query file")
    require(answers.keys() == queries.keys(), "incomplete direct answers")
    inputs = sha256(frozen).hexdigest()
    journals = {key: external(directory / (key + ".jsonl"), key, graph, inputs, queries) for key in ENGINES}
    dissent = {key: {} for key in ENGINES}
    proof = []
    for name, query in queries.items():
        answer = answers[name]
        require(valid_signature(answer), "invalid graph equation result")
        for key, records in journals.items():
            row = records[name]
            if row["status"] != "ok":
                dissent[key][name] = row["status"]
            elif row["typed"] != answer:
                dissent[key][name] = "disagreement"
        item = template(name, query)
        if any(name not in split for split in dissent.values()):
            item.update(status="ok", typed=answer)
        else:
            item.update(status="reference_error", reason="unconfirmed equation")
        proof.append(item)
    return dict(format="yago-suite-v1", nt=graph["sha256"], triples=graph["triples"],
                cases=proof, pyoxigraph=OX, arq="5.4.0", queries_sha256=inputs,
                reference_method=METHOD, reference_version=VERSION, exceptions=dissent)


def freeze(root, scale):
    import pyoxigraph as ox
    require(ox.__version__ == OX, "wrong parser")
    graph = json.loads((root / "manifest.json").read_bytes())["graphs"][scale]
    source = root / (scale + ".nt")
    require(digest(source) == graph["sha256"], "wrong graph")
    g = Graph(ox.parse(path=source, format=ox.RdfFormat.N_TRIPLES), ox)
    require(g.predicates == graph["predicates"] and sum(g.predicates.values()) == graph["triples"],
            "different predicate table")
    directory = root / scale
    answers = dict(g.answers())
    result = reconcile(directory, graph, answers)
    with (directory / "direct.json").open("xb") as out:
        out.write(encoded(answers))
    with (directory / "proof.jsonl").open("x") as out:
        for row in result["cases"]:
            print(json.dumps(row, sort_keys=True), file=out)
    with (directory / "manifest.json").open("xb") as out:
        out.write(encoded(result))
    print(scale, len(result["cases"]), result["exceptions"], digest(directory / "manifest.json"))
    require(all(row["status"] == "ok" for row in result["cases"]), "reference errors retained")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("scale", choices=SCALES)
    args = parser.parse_args()
    freeze(args.root, args.scale)
