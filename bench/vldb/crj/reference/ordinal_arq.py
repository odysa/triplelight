#!/usr/bin/env python3
"""Finish wide or literal-bearing supplemental checks with the pinned Jena worker."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from closure_check import HERE, WD, cases, digest, hdt, manifest, mapping, read_bag
from ordinal_check import expand
from reference import Jena, check_body, session


def decompose(case):
    """Group the common direct links only after checking every alternative."""
    _, arms = expand(case)
    p, q, *_ = re.findall(rb"<[^<>\s]+>", case.query)
    links = b"?x1 " + p + b" ?x2 . ?x1 " + q + b" ?x3 . "
    if case.key != "c2rpqs/222" or any(not arm.endswith(links + b"}") for arm in arms):
        raise ValueError("unexpected expansion")
    return links, [arm.removesuffix(links + b"}") + b"}" for arm in arms]


def roots(wire):
    """Read one full arm, retaining the multiplicity of each bound root."""
    first = wire.tell()
    count, _ = read_bag(wire, {"x1"})
    end = wire.tell()
    wire.seek(first)
    wire.readline()
    terms = Counter(wire.readline().split()[1] for _ in range(count))
    result = {}
    for _ in range(len(terms)):
        _, code, iri = wire.readline().split()
        if iri in result or re.search(rb'[<>"{}|^`\\\x00-\x20]', iri):
            raise ValueError("cannot safely serialize root IRI")
        result[iri] = terms[code]
    if wire.readline() != b"E %d\n" % count or wire.tell() != end:
        raise ValueError("unexpected source bag")
    return result


def witnesses(args, arms):
    source = [WD / "jena/HdtVariant.java", HERE / "HdtSupport.java"]
    with tempfile.TemporaryDirectory(prefix="ordinal-branches-") as scratch, tempfile.TemporaryFile() as wire:
        command = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", command[-1], "-d", scratch, *source], check=True)
        command[-1] = scratch + os.pathsep + command[-1]
        command.extend(["HdtSupport", args.store, str(args.expected_triples), "-", "-",
                        str(args.expected_subjects), args.index / "reverse.foq", *args.mapping])
        subprocess.run(command, input=b"\n".join(arms) + b"\n", stdout=wire, check=True, timeout=args.timeout)
        wire.seek(0)
        result = Counter()
        counts = []
        for _ in arms:
            part = roots(wire)
            counts.append(sum(part.values()))
            result.update(part)
        if wire.read():
            raise ValueError("unexpected witness data")
    return result, counts


def join(worker, case, links, multiplicities, limit):
    """Use disjoint VALUES batches so each direct-link witness is read once."""
    bindings = []
    keys = list(multiplicities)
    for start in range(0, len(keys), 256):
        batch = keys[start:start+256]
        terms = b" ".join(b"<"+value+b">" for value in batch)
        query = b"SELECT * WHERE { VALUES ?x1 { " + terms + b" } " + links + b"}"
        sample, body = worker.ask(query)
        if body is None:
            return sample
        checked = check_body(body, case.variables, limit, sample["jena_rows"])
        if checked["status"] != "ok":
            return checked
        for row in json.loads(body)["results"]["bindings"]:
            root = row["x1"]["value"].encode()
            if set(row) != case.variables or row["x1"]["type"] != "uri" or root not in batch:
                raise ValueError("wrong direct-link binding")
            if len(bindings)+multiplicities[root] > limit:
                return {"status": "oversized_rows"}
            bindings.extend([row]*multiplicities[root])
    doc = dict(head=dict(vars=sorted(case.variables)), results=dict(bindings=bindings))
    return check_body(json.dumps(doc).encode(), case.variables, limit, len(bindings))


def run(args):
    case = next(c for c in cases(args.source, "full") if c.key == args.case)
    proof = manifest([case], "ordinal-arq-v1")
    sources = [Path(__file__), HERE / "closure_check.py", HERE / "ordinal_check.py",
               WD / "jena/HdtVariant.java", HERE / "HdtSupport.java"]
    proof.update(hdt.identity(args), engine="Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10",
                 max_rows=args.max_rows, max_bytes=args.max_bytes, timeout_s=args.timeout,
                 grace_s=args.grace, sources={f.name: digest(f.read_bytes()) for f in sources})
    proof["index_sha256"] = hdt.verify_index(args.index, proof["hdt_sha256"])
    args.mapping = mapping(WD / "variant.json", proof)
    if case.key == "c2rpqs/222":
        links, arms = decompose(case)
        counts, proof["arm_rows"] = witnesses(args, arms)
        proof["distinct_roots"] = len(counts)
    with session("jena", args.java, args, Jena) as worker:
        worker.start()
        if case.key == "paths/652":
            sample, body = worker.ask(case.query)
            if body is not None:
                sample.update(check_body(body, case.variables, args.max_rows, sample["jena_rows"]))
        else:
            sample = join(worker, case, links, counts, args.max_rows)
    proof["status"] = sample["status"]
    proof["answers"] = {case.key: sample["typed"]} if proof["status"] == "ok" else {}
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--case", required=True, choices=("paths/652", "c2rpqs/222"))
    parser.set_defaults(heap_mb=3072, max_rows=1_000_000, max_bytes=512 << 20,
                        timeout=180, grace=2, startup_timeout=300)
    args = parser.parse_args()
    hdt.validate(parser, args)
    if args.fixture_triples is not None:
        parser.error("use the pinned corpus")
    report = run(args)
    with args.output.open("x") as sink:
        print(json.dumps(report, indent=2), file=sink)
    print(report["status"], report["answers"])
    if report["status"] != "ok":
        raise SystemExit(1)
