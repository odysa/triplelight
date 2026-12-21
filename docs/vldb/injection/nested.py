"""Typed nested OPTIONAL and flat controls on HTTP, IDs and owned using private tiny stores."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from xml.etree import ElementTree

from .mutations import A, C, examples
from ..cardinality import volume_probe
from ..cardinality.capture import canonical
from ..cardinality.volume_packet import json_term, typed, INTEGER
from ..rescore import RESULTS
from audit_pack import require
from prepare import digest

PIN = "601c4d5306e44151896359dacee0def65a33212f187f073d5bda724e84eb1e1f"


def reference(path):
    ns = "{http://www.w3.org/2005/sparql-results#}"
    doc = ElementTree.parse(path)
    names = [x.attrib["name"] for x in doc.findall(f"./{ns}head/{ns}variable")]
    bindings = []
    for result in doc.findall(f"./{ns}results/{ns}result"):
        row = {}
        for field in result:
            [value] = field
            require(value.tag == ns + "literal" and value.attrib["datatype"] == INTEGER, "unexpected W3C term")
            row[field.attrib["name"]] = {"type": "literal", "datatype": INTEGER, "value": value.text}
        bindings.append(row)
    return names, bindings


def w3c(folder):
    checks = (RESULTS / "wd-injection-bounds/w3c.sha").read_bytes()
    require(digest(checks) == PIN, "wrong file inventory")
    for line in checks.decode().splitlines():
        value, name = line.split()
        require(digest((folder / name).read_bytes()) == value, "wrong pinned algebra suite")
    tests = []
    for label, base in (("nested-opt-1", "two-nested-opt"), ("nested-opt-2", "two-nested-opt-alt")):
        lines = (folder / f"{base}.rq").read_text().splitlines()
        q = " ".join(s.strip() for s in lines if s.strip() and not s.lstrip().startswith("#"))
        tests.append((label, q, *reference(folder / f"{base}.srx")))
    return (folder / "two-nested-opt.ttl").read_bytes(), tests


def local():
    wanted = {"nested-conflict": (["x0", "x1"], {"x0": A}),
              "two-omissions": (["x0", "x1", "x2"], {"x0": C, "x2": A})}
    for name, triples, _, q, _, _ in examples():
        if name in wanted:
            variables, row = wanted[name]
            graph = "".join(" ".join(t) + " .\n" for t in triples).encode()
            yield name, graph, len(triples), [(name, q, variables, [{k: json_term(v) for k, v in row.items()}])]


def count(query):
    require("SELECT *" in query, "unexpected projection")
    return query.replace("SELECT *", "SELECT (COUNT(*) AS ?n)")


def simple(tests):
    for identifier, query, names, rows in tests:
        yield identifier, query, names, rows
        yield identifier + "-count", count(query), ["n"], [{"n": json_term(f'"{len(rows)}"^^<{INTEGER}>')}]


def run_one(folder, work, label, graph, triples, tests, *, expand=simple, embedded=False):
    dataset = work / label
    dataset.mkdir()
    (dataset / "tmp").mkdir()
    source = dataset / ("graph.ttl" if label == "w3c" else "graph.nt")
    source.write_bytes(graph)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TRIPLELIGHT_", "TL_"))}
    env["RAYON_NUM_THREADS"] = "1"
    with (dataset / "build.log").open("xb") as log:
        subprocess.run([folder / "triplelight", "build-disk", source, dataset / "db",
                        "--build-external", "--parallel-load=1", "--build-memory-mb=256"],
                       check=True, timeout=60, stdout=log, stderr=log, env=env)
    texts, cases = [], {}
    for tag, text, cols, answers in expand(tests):
        expected = typed(canonical(dict(head=dict(vars=cols), results=dict(bindings=answers))), False)
        cases[tag] = dict(query=digest(text.encode()), expected=expected, outcomes={})
        texts.append(text)
    for mode, binary in volume_probe.MODES.items():
        if embedded and mode == "http":
            continue
        replies = volume_probe.worker_replies(mode, folder / binary, dataset, env, triples, texts)
        for spec, (status, body, n) in zip(cases.values(), replies, strict=True):
            actual = typed(body, False) if body else None
            if status == "ok":
                require(n is None or n == actual[0], "different row count in header")
                status = "match" if actual == spec["expected"] else "different"
            spec["outcomes"][mode] = dict(status=status, observed=actual)
    return dict(dataset=digest(graph), triples=triples, cases=cases)


def run(folder, work, suite):
    revision, binaries = volume_probe.verified(folder)
    work.mkdir()
    records = {label: run_one(folder, work, label, data, n, tests) for label, data, n, tests in local()}
    if suite:
        graph, tests = w3c(suite)
        records["w3c"] = run_one(folder, work, "w3c", graph, 4, tests)
    return dict(revision=revision, binaries=binaries, limits=volume_probe.LIMITS, suite=PIN if suite else None,
                trials=records)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("release", type=Path)
    args.add_argument("scratch", type=Path)
    args.add_argument("--w3c", type=Path)
    options = args.parse_args()
    print(json.dumps(run(options.release, options.scratch, options.w3c), sort_keys=True, indent=2))
