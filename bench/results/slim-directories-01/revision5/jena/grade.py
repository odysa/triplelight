#!/usr/bin/env python3
"""Replay an independent ARQ cross-check without Java or the fixture generator."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
SIZES = {"small": 36_109, "full": 1_000_717}
PINS_SHA = "5cebb53827308bc0cdd4315ff34b10f44f63ab66340f9be773643e548d1028e7"
RUNTIME_SHA = "17eb44a08caf7b73e4c3ae041613e21ead7c7e894d07d5e1b68b6d7add33ed4d"
GENERATOR_SHA = "6b4ea40cf30eed42dc0c3c3f32a1506fb02997170c31100d539d7ca5911549b4"
ENGINE = {"kind": "engine", "jena": "5.4.0", "jdk": 21, "processors": 1}
FLAGS = ["-XX:ActiveProcessorCount=1", "-Xmx2g", "-XX:+UseSerialGC", "-XX:-UsePerfData",
         "-Djava.awt.headless=true", "-Dfile.encoding=UTF-8"]
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def checked(path, digest):
    blob = path.read_bytes()
    require(sha(blob) == digest, f"wrong digest for {path.name}")
    return blob


def encode(obj):
    return (json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON member")
    return obj


def invalid(_):
    raise ValueError("invalid JSON number")


def parse(blob):
    obj = json.loads(blob.decode("utf-8"), object_pairs_hook=unique,
                     parse_constant=invalid, parse_float=invalid)
    require(type(obj) is dict, "JSON object required")
    return obj


def shape(obj, keys, label):
    require(type(obj) is dict and set(obj) == set(keys), f"invalid {label} fields")


def runtime():
    lines = checked(HERE / "runtime.sha256", RUNTIME_SHA).decode("ascii").splitlines()
    pins = [tuple(line.split("  ")) for line in lines]
    names = [name for _, name in pins]
    require(len(pins) == len(set(names)) == 41 and names[:2] == ["bin/java", "bin/javac"]
            and all(name.endswith(".jar") for name in names[2:]), "bad runtime inventory")
    return pins


def fixtures(sources):
    """Tie every raw query, result and geometry byte to the original immutable panel."""
    pins = parse(checked(HERE / "pins.json", PINS_SHA))
    shape(sources, SIZES, "scales")
    result = {}
    for scale, triples in SIZES.items():
        pin = pins[scale]
        texts = sources[scale]
        names = sorted(k[8:-3] for k in texts
                       if re.fullmatch(r"queries/q[0-9]{2}_[a-z0-9_]+[.]rq", k))
        require(len(names) == 16 and all(s.startswith(f"q{i:02d}_") for i, s in enumerate(names, 1)),
                "wrong query roster")
        paths = ["geometry.json"] + [f"queries/{s}.rq" for s in names]
        paths += [f"expected/{s}.json" for s in names]
        shape(texts, paths, "fixture")
        raw = {k: v.encode("utf-8") for k, v in texts.items()}
        hashes = {k: sha(v) for k, v in raw.items()}
        hashes["graph.nt"] = pin["graph_nt_sha256"]
        sums = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode("ascii")
        require(sha(sums) == pin["manifest_sha256"], f"wrong {scale} input manifest")
        require(parse(raw["geometry.json"])["triples"] == triples, "geometry mismatch")
        cases = [(name, hashes[f"queries/{name}.rq"], hashes[f"expected/{name}.json"],
                  parse(raw[f"expected/{name}.json"])) for name in names]
        result[scale] = (pin, cases)
    return result


def rows(body):
    shape(body, ("head", "results"), "result")
    shape(body["head"], ("vars",), "head")
    shape(body["results"], ("bindings",), "solutions")
    variables = body["head"]["vars"]
    require(type(variables) is list and variables and all(type(x) is str for x in variables)
            and len(set(variables)) == len(variables), "invalid variables")
    bindings = body["results"]["bindings"]
    require(type(bindings) is list, "solutions must be a list")
    for row in bindings:
        shape(row, variables, "binding")
        for term in row.values():
            require(type(term) is dict and type(term.get("value")) is str, "non-string RDF value")
            if term.get("type") == "uri":
                shape(term, ("type", "value"), "URI")
            else:
                shape(term, ("type", "value", "datatype"), "literal")
                require(term["type"] == "literal" and term["datatype"] == INTEGER,
                        "wrong RDF kind or datatype")
    return bindings


def compare(reference, observed):
    want = rows(reference)
    got = rows(observed)
    require(observed["head"] == reference["head"], "projection or variable order mismatch")
    require(len(got) == len(want), "wrong cardinality")
    if got != want:
        require(Counter(map(encode, got)) != Counter(map(encode, want)), "wrong row order")
        raise ValueError("RDF term, lexical form or multiplicity mismatch")
    return len(got)


def check_context(context):
    source = HERE / "SlimJena.java"
    require(context["exit_code"] == 0 and type(context["exit_code"]) is int, "JVM failed")
    require(context["runtime_sha256"] == RUNTIME_SHA and context["flags"] == FLAGS,
            "unrecognized runtime settings")
    require(context["source_sha256"] == sha(source.read_bytes()), "Java source mismatch")
    require(context["runner_sha256"] == sha((HERE / "run.py").read_bytes()), "launcher mismatch")
    require(context["grader_sha256"] == sha(Path(__file__).read_bytes()), "grader mismatch")
    require(context["generator_sha256"] == GENERATOR_SHA, "generator mismatch")
    checked(HERE / "panel.py", GENERATOR_SHA)
    recorded = runtime()
    binaries = context["binaries"]
    shape(binaries, ("bin/java", "bin/javac"), "JDK inventory")
    require(all(re.fullmatch(r"[a-f0-9]{64}", h) for h in binaries.values()), "JDK digest")
    require(context["same_jdk"] is (binaries == {k: v for v, k in recorded[:2]}),
            "JDK identity mismatch")
    require(context["jar_count"] == 39 and context["checked_after_run"] is True,
            "unconfirmed jar or input check")


def evaluate(sources, stream):
    panel = fixtures(sources)
    lines = stream.splitlines()
    errors, cases, graphs = [], [], []
    index = 0

    def read():
        nonlocal index
        index += 1
        require(index <= len(lines), "missing JVM observation")
        return parse(lines[index - 1])

    caught = (ValueError, TypeError, KeyError, RecursionError)
    try:
        require(encode(read()) == encode(ENGINE), "wrong engine header")
    except caught as error:
        errors.append(["engine", str(error)])
    for scale, (pin, suite) in panel.items():
        descriptor = dict(kind="graph", scale=scale, sha256=pin["graph_nt_sha256"],
                          triples=SIZES[scale])
        try:
            graph = read()
            require(encode(graph) == encode(descriptor), "graph fingerprint or cardinality mismatch")
            graphs.append(graph)
        except caught as error:
            errors.append([scale, str(error)])
        for name, qhash, ehash, expected in suite:
            record = dict(scale=scale, id=name, query_sha256=qhash, expected_sha256=ehash, ok=False)
            cases.append(record)
            try:
                actual = read()
                shape(actual, ("kind", "scale", "id", "query_sha256", "rows", "body"), "observation")
                require(actual["kind"] == "answer" and actual["scale"] == scale
                        and actual["id"] == name, "wrong case or execution order")
                require(actual["query_sha256"] == qhash, "raw query digest mismatch")
                count = compare(expected, actual["body"])
                require(type(actual["rows"]) is int and actual["rows"] == count, "reported row count")
                record.update(rows=count, ok=True, result_sha256=sha(encode(actual["body"])))
            except caught as error:
                errors.append([scale, name, str(error)])
    if index != len(lines):
        errors.append(["stream", f"expected {index} records, got {len(lines)}"])
    return dict(ok=not errors, engine=ENGINE, graphs=graphs, checked=len(cases),
                passed=sum(c["ok"] for c in cases), rows=sum(c.get("rows", 0) for c in cases),
                errors=errors, cases=cases, observations_sha256=sha(stream))


def replay(directory):
    context = parse((directory / "context.json").read_bytes())
    inputs = (directory / "inputs.json").read_bytes()
    stream = (directory / "observations.jsonl").read_bytes()
    report = evaluate(parse(inputs), stream)
    try:
        check_context(context)
        require(sha(inputs) == context["inputs_sha256"] and sha(stream) == context["observations_sha256"],
                "captured bytes differ from receipt")
    except (KeyError, ValueError, TypeError) as error:
        report["ok"] = False
        report["errors"].append(["context", str(error)])
    return report


def summary(report):
    return {k: report[k] for k in ("ok", "checked", "passed", "rows", "errors", "observations_sha256")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", nargs="?", type=Path, default=HERE / "receipts")
    path = parser.parse_args().receipts
    report = replay(path)
    require(encode(report) == (path / "report.json").read_bytes(), "saved verdict does not reproduce")
    sys.stdout.buffer.write(encode(summary(report)))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
