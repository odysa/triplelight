#!/usr/bin/env python3
"""Prepare or verify one local value-study fixture and its independent Jena answers."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from generators import JAVA, generate
from inputs import digest, references, texts

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "sources.json").read_text())


def expected_answers(suite, queries):
    with (HERE / "oracle.tsv").open(newline="") as stream:
        rows = [r for r in csv.DictReader(stream, delimiter="\t") if r["suite"] == suite]
    if not queries or list(queries) != [r["key"] for r in rows]:
        raise ValueError(f"{suite} query names or order changed")
    for row in rows:
        key = row["key"]
        if digest(queries[key].encode()) != row["query_sha256"]:
            raise ValueError(f"{suite} query text changed for {key}")
    return rows


def check_source(path, spec):
    size = path.stat().st_size
    if size != spec["source_bytes"]:
        raise ValueError(f"{path.name} contains {size} bytes, expected {spec['source_bytes']}")
    sha = hashlib.sha256()
    lines = 0
    with path.open("rb") as stream:
        while block := stream.read(1 << 20):
            sha.update(block)
            lines += block.count(b"\n")
    if lines != spec["lines"] or sha.hexdigest() != spec["source"]:
        raise ValueError(f"{path.name} differs from sources.json ({lines} lines, {sha.hexdigest()})")
    print(f"{path.name} verified, {lines} lines, {sha.hexdigest()}", flush=True)


def classpath(file):
    if not file:
        raise ValueError("Jena 5.4.0 --classpath file required, see SOURCES.md")
    jars = [Path(p).resolve(strict=True) for p in file.read_text().strip().split(os.pathsep)]
    jena = {p.name for p in jars if p.name.startswith("jena-")}
    required = {f"jena-{module}-5.4.0.jar" for module in ("cmds", "core", "arq", "tdb2")}
    if not required <= jena or any(not j.endswith("-5.4.0.jar") for j in jena):
        raise ValueError("expected Jena 5.4.0 Maven classpath")
    return os.pathsep.join(map(str, jars))


def oracle(source, model, queries, work, cp):
    subprocess.run(["javac", "-cp", cp, "-d", work, HERE / "ArqAnswers.java"], check=True)
    java = [*JAVA, "-Xms1g", "-Xmx14g", "-cp", str(work) + os.pathsep + cp]
    graph = source
    if model == "tdb2":
        graph = work / "tdb2"
        subprocess.run([*java, "tdb2.tdbloader", "--loader=phased", "--loc", graph, source],
                       cwd=work, check=True)
    elif model != "memory":
        raise ValueError(f"unknown Jena model {model}")
    requests = []
    for key, query in queries.items():
        request = work / (key + ".rq")
        request.write_text(query)
        requests.append(request)
    answers = work / ("jena-" + source.stem)
    log = work / (source.stem + ".jena.log")
    with log.open("xb") as stream:
        subprocess.run([*java, "ArqAnswers", graph, answers, *requests],
                       cwd=work, stdout=stream, check=True)
    answers.rename(source.parent / answers.name)
    log.rename(source.parent / log.name)


def check_answers(suite, refs, distinct, spec, expected, strict_wire):
    if distinct != spec["distinct"]:
        raise ValueError(f"{suite} Jena counted {distinct} triples, expected {spec['distinct']}")
    failures, changed = [], []
    for row in expected:
        key = row["key"]
        ref = refs[key]
        if ref["query"] != row["query_sha256"]:
            failures.append(f"{key} query mismatch")
        elif ref["status"] != "ok":
            failures.append(f"{key} {ref['status']}")
        elif ref["typed"] != [int(row["rows"]), row["typed_sha256"]]:
            failures.append(f"{key} typed mismatch")
        elif ref["wire"] != row["wire_sha256"]:
            changed.append(key)
    if changed:
        print(f"{suite} same typed result, different wire bytes for {', '.join(changed)}")
    if failures or (strict_wire and changed):
        raise ValueError(f"{suite} ARQ drift: {', '.join(failures) or 'wire mismatch'}")
    hashes = "typed and wire" if strict_wire else "typed"
    print(f"{suite} matched the count of {distinct} distinct triples and {len(refs)} {hashes} digests")


def verify_receipt(path, suite, spec, expected):
    with gzip.open(path) as stream:
        plan = json.load(stream)["plan"]
    keys = [row["key"] for row in expected]
    if plan["suite"] != suite or plan["order"] != keys or set(plan["references"]) != set(keys):
        raise ValueError(f"{suite} receipt corpus changed")
    if any(plan[k] != spec[k] for k in ("source", "source_bytes", "lines")):
        raise ValueError(f"{suite} receipt source changed")
    check_answers(suite, plan["references"], plan["distinct"], spec, expected, strict_wire=True)


def prepare(args):
    data = args.data.resolve()
    suite = args.suite
    spec = MANIFEST["fixtures"][suite]
    queries = texts(suite)
    expected = expected_answers(suite, queries)
    if args.stage == "receipt":
        return verify_receipt(data / (suite + ".json.gz"), suite, spec, expected)
    source = data / (suite + ".nt")
    log = data / (suite + ".jena.log")
    answers = data / ("jena-" + suite)
    create = args.stage in ("all", "source") and not source.exists()
    run_arq = args.stage == "oracle" or (args.stage == "all" and not log.exists())
    if run_arq and (answers.exists() or log.exists()):
        raise FileExistsError("refusing to overwrite existing ARQ files, use a clean directory")
    cp = classpath(args.classpath) if run_arq or (create and suite == "lubm100") else None
    if create:
        data.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=data) as work:
            generated = generate(args, MANIFEST, Path(work), cp)
            check_source(generated, spec)
            generated.rename(source)
    else:
        check_source(source, spec)
    if run_arq:
        with tempfile.TemporaryDirectory(dir=data) as work:
            oracle(source, spec["model"], queries, Path(work), cp)
    if args.stage != "source":
        with tempfile.TemporaryDirectory() as work:
            refs, distinct = references(data, suite, queries, Path(work))
        check_answers(suite, refs, distinct, spec, expected, args.strict_wire)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=MANIFEST["fixtures"])
    parser.add_argument("--data", required=True, type=Path, help="runner input directory or packed receipt folder")
    parser.add_argument("--stage", choices=("source", "oracle", "verify", "receipt", "all"), default="all",
                        help="all prepares missing files and verifies existing ones")
    parser.add_argument("--archives", type=Path, default=Path.cwd(), help="local generator archives")
    parser.add_argument("--boost-include", type=Path, help="WatDiv Boost headers directory")
    parser.add_argument("--classpath", type=Path, help="Jena 5.4.0 Maven classpath file")
    parser.add_argument("--strict-wire", action="store_true", help="require byte-identical JSON")
    prepare(parser.parse_args())


if __name__ == "__main__":
    main()
