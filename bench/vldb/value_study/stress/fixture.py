"""Frozen aggregate-order challenge. Materialize inputs without running a database."""

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from run_queries import canonical

PIN = "39d9cd41569e5b9fa05b2d5e5c1cb28593f4bbda42d755568110f8de40817312"
ARMS = ("jena", "main", "legacyU", "U")
WRAPS = {
    "direct": "%s",
    "unmatched": "%s OPTIONAL { ?k <urn:missing> ?c }",
    "multi": "%s OPTIONAL { ?k <urn:copy> ?c }",
    "filter": "%s OPTIONAL { ?k <urn:copy> ?c } FILTER(?c=<urn:a>)",
    "bound": "%s BIND(?v AS ?x)",
    "semi": "%s FILTER EXISTS { ?k <urn:copy> ?c }",
    "except": "%s MINUS { ?k <urn:missing> ?c }",
    "one-group": "%s VALUES ?z { 1 }",
    "union": "{ %s } UNION { ?k <urn:absent> ?v }",
    "relate": "%s OPTIONAL { ?c <urn:ref> ?v }",
    "nested": "{ SELECT * WHERE { %s } }",
    "ordered": "{ SELECT ?k ?v WHERE { %s } ORDER BY DESC(?v) LIMIT 3 }",
    "guard": "%s OPTIONAL { ?k <urn:copy> ?c FILTER(?c = <urn:a>) }",
    "pair": "%s BIND(?v AS ?x) FILTER(BOUND(?x))",
    "conditional": "%s OPTIONAL { ?k <urn:copy> ?c FILTER(?v != 0 && ?c=<urn:a>) }",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def parse(raw):
    def unique(items):
        record = dict(items)
        require(len(record) == len(items), "duplicate field")
        return record

    def reject(token):
        raise ValueError("invalid JSON number")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def queries():
    result = {}
    for family in ("i", "d"):
        for key, wrapper in WRAPS.items():
            var = "?x" if key in ("bound", "pair") else "?v"
            body = wrapper % f"?k <urn:{family}> ?v"
            for mode, expr in {
                "sum": f"(SUM({var}) AS ?s)",
                "both": f"(SUM({var}) AS ?s) (AVG({var}) AS ?a)",
                "distinct": f"(SUM(DISTINCT {var}) AS ?s)",
                "expr": f"(SUM({var} + 0) AS ?s)",
            }.items():
                result[f"{family}-{key}-{mode}"] = f"SELECT {expr} WHERE {{ {body} }}\n".encode()
    return dict(sorted(result.items()))


def registered():
    raw = (HERE / "registration.json").read_bytes()
    require(digest(raw) == PIN, "changed registration")
    reg = parse(raw)
    for name, expected in reg["files"].items():
        require(digest((HERE / name).read_bytes()) == expected, f"changed {name}")
    bodies = parse((HERE / "bodies.json").read_bytes())
    for name, body in bodies.items():
        raw = body["text"].encode()
        require(digest(raw) == body["sha256"] and body["sha256"][:12] == name
                and canonical(raw, False) == body["typed"], "changed response")
    with (HERE / "cases.tsv").open() as stream:
        entries = list(csv.DictReader(stream, delimiter="\t"))
    texts = queries()
    require(len(texts) == reg["requests"] == 120 and [r["case"] for r in entries] == list(texts),
            "incomplete assignment")
    require(all(digest(texts[r["case"]]) == r["query_sha256"] for r in entries), "changed SELECT")
    require({r[arm] for r in entries for arm in ARMS} == bodies.keys(), "wrong answer inventory")
    answers = {arm: {r["case"]: bodies[r[arm]]["text"].encode() for r in entries} for arm in ARMS}
    return reg, texts, answers


def materialize(folder, texts):
    folder.mkdir()
    (folder / "source.nt").write_bytes((HERE / "source.nt").read_bytes())
    for key, raw in texts.items():
        (folder / (key + ".rq")).write_bytes(raw)


def check_inputs(folder, texts):
    require((folder / "source.nt").read_bytes() == (HERE / "source.nt").read_bytes(), "changed graph")
    require({p.stem: p.read_bytes() for p in folder.glob("*.rq")} == texts, "different SELECTs")


def verify_original(folder, texts, answers, spec):
    check_inputs(folder, texts)
    for arm in ARMS:
        require({p.stem: p.read_bytes() for p in (folder / arm).glob("*.json")} == answers[arm],
                f"changed {arm} answers")
    binary = folder / "ArqAnswers.class"
    if binary.exists():
        require(digest(binary.read_bytes()) == spec["original_class_sha256"], "changed original ARQ class")
    lines = (folder / "oracle.log").read_text().splitlines()
    require(lines[0] == "ready 10" and len(lines) == 121, "incomplete Jena log")
    for key, line in zip(texts, lines[1:], strict=True):
        name, status, _, size = line.split()
        require((name, status) == (key, "ok") and int(size) == len(answers["jena"][key]), "Jena outcome drift")


def check_java(cp_file, spec):
    require(digest((HERE.parent / "ArqAnswers.java").read_bytes()) == spec["java_source_sha256"]
            and digest((HERE.parents[1] / "yago_http/pom.xml").read_bytes()) == spec["pom_sha256"],
            "unrecognized ARQ source or Maven dependencies")
    paths = [Path(name) for name in cp_file.read_text().strip().split(os.pathsep)]
    pins = (HERE / "classpath.sha256").read_text().splitlines()
    require(len(paths) == len(pins) == spec["jars"], "wrong classpath length")
    hashes = []
    for path, line in zip(paths, pins, strict=True):
        expected, artifact = line.split("  ")
        require(path.name == Path(artifact).name and digest(path.read_bytes()) == expected, "wrong JAR or order")
        hashes.append(bytes.fromhex(expected))
    require(digest(b"".join(hashes)) == spec["ordered_jars_sha256"], "classpath drift")
