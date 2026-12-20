#!/usr/bin/env python3
"""An HDT oracle for unbound p* / q paths, including object-only blank nodes."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from closure_check import WD, hdt, cases, manifest, digest, mapping

IDS = ("paths/143", "paths/144", "paths/155")


def signature(rows):
    """Under an IRI-only first column, each blank node is determined up to
    renaming by its multiset of IRI sources. Preserve equal neighborhoods.
    """
    fixed, blank = [], defaultdict(list)
    for source, kind, value in rows:
        if kind == "uri":
            fixed.append([source, value])
        elif kind == "bnode":
            blank[value].append(source)
        else:
            raise ValueError("unsupported target")
    value = [sorted(fixed), sorted(sorted(xs) for xs in blank.values())]
    body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    return dict(iri_pairs=len(fixed), blank_nodes=len(blank),
                blank_pairs=sum(map(len, blank.values())), modulo_blank_sha256=hashlib.sha256(body).hexdigest())


def observed(body, variables):
    document = json.loads(body)
    source, target = variables
    if sorted(document["head"]["vars"]) != sorted(variables):
        raise ValueError("unexpected projection")
    edges = []
    for row in document["results"]["bindings"]:
        if set(row) != {source, target} or row[source]["type"] != "uri":
            raise ValueError("unsupported row")
        if any(set(term) != {"type", "value"} for term in row.values()):
            raise ValueError("unexpected term")
        edges.append((row[source]["value"], row[target]["type"], row[target]["value"]))
    return signature(edges)


def read(stream, case, limit):
    op, src, end, *fields = stream.readline().decode().split()
    if op != "C" or {src, end} != set(case.variables):
        raise ValueError("incorrect variables")
    names = ["step", "step_shared_objects", "suffix", "suffix_subjects", "overlap", "one_step", "rows"]
    report = dict(zip(names, map(int, fields), strict=True), variables=[src, end])
    op, *fields = stream.readline().decode().split()
    if op != "W":
        raise ValueError("missing traversal work")
    counters = ["visited", "max_visited", "active_rows", "max_active", "pivot_values",
                "residual_values", "lower_rows", "witnesses"]
    work = dict(zip(counters, map(int, fields), strict=True))
    if (any(v < 0 for v in work.values())
            or work["active_rows"] > work["visited"]
            or work["max_active"] > work["max_visited"]
            or work["lower_rows"] > report["rows"] or work["witnesses"] > report["rows"]):
        raise ValueError("inconsistent traversal work")
    report["work"] = work
    rows, terms = [], {}
    for line in stream:
        op, *data = line.decode().split()
        if op == "R" and len(data) == 2 and not terms:
            rows.append(data)
        elif op == "D" and data[0] not in terms:
            key, kind, *values = data
            if kind == "uri" and len(values) == 1:
                terms[key] = kind, values[0]
            elif kind == "bnode" and not values:
                terms[key] = kind, key
            else:
                raise ValueError("invalid term")
        elif op == "E" and not data:
            break
        else:
            raise ValueError("unexpected HDT result record")
    else:
        raise ValueError("missing HDT end marker")
    if report["rows"] <= limit:
        if len(rows) != report["rows"] or any(terms[s][0] != "uri" for s, _ in rows):
            raise ValueError("incomplete or unsupported bag")
        report["bag"] = signature((terms[s][1], *terms[o]) for s, o in rows)
    elif rows or terms:
        raise ValueError("unexpected partial bag")
    return report


def compute(args):
    pool = {c.key: c for c in cases(args.source, "full")}
    selected = [pool[k] for k in IDS]
    evidence = manifest(selected, "unbound-star-suffix-v1")
    limit = 700_000 if args.wide else 100_000
    evidence.update(hdt.identity(args), materialized_at_most=limit)
    evidence["index_sha256"] = hdt.verify_index(args.index, evidence["hdt_sha256"])
    plan = mapping(WD / "variant.json", evidence)
    source = [WD / "jena/HdtVariant.java", ROOT / "HdtOpen.java"]
    evidence["sources"] = {f.name: digest(f.read_bytes()) for f in [*source, Path(__file__)]}
    evidence["java"] = subprocess.check_output([args.java, "-version"], text=True,
                                                stderr=subprocess.STDOUT).splitlines()[0]
    evidence["engine"] = "HDT subject-role BFS from every suffix key with explicit reflexive base"
    with tempfile.TemporaryDirectory(prefix="suffix-") as scratch, tempfile.TemporaryFile() as wire:
        command = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", command[-1], "-d", scratch, *source], check=True)
        command[-1] = scratch + os.pathsep + command[-1]
        # Keep the mapping process separate from raw adjacency storage.
        # Identity and numeric reachability are invariant under the checked
        # injection. Materialized objects must have unchanged lexical forms.
        command.remove("-XX:+ExitOnOutOfMemoryError")
        payload = b"".join(case.query + b"\n" for case in selected)
        for stage in ("mapping", "numeric"):
            job = [*command, "HdtOpen", args.store, str(args.expected_triples), stage, str(limit),
                   str(args.expected_subjects), args.index / "reverse.foq", *plan]
            result = subprocess.run(job, input=payload, stdout=wire, timeout=args.timeout)
            if result.returncode:
                raise ValueError(f"{stage} exited {result.returncode}")
        wire.seek(0)
        evidence["answers"] = {case.key: read(wire, case, limit) for case in selected}
        if wire.read():
            raise ValueError("unexpected extra result")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--wide", action="store_true", help="materialize bags up to 700,000 rows separately")
    args = parser.parse_args()
    hdt.validate(parser, args)
    if args.fixture_triples is not None or args.timeout < 1 or not shutil.which("javac"):
        parser.error("use the pinned data and a JDK with a positive timeout")
    result = compute(args)
    with args.output.open("x") as stream:
        print(json.dumps(result, indent=2), file=stream)
