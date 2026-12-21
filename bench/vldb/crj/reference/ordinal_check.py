#!/usr/bin/env python3
"""Independent bags for three supplemental queries outside the ten-case panel."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from closure_check import HERE, WD, hdt, cases, manifest, digest, mapping, read_bag


def expand(case):
    """Reduce the two unsupported shapes to existing, independent HDT interpreters."""
    if case.key == "paths/652":
        return "HdtSupport", [case.query]
    if case.key == "paths/645":
        match = re.fullmatch(rb"SELECT \* WHERE \{ \?x1 \((<[^<>\s]+>)\)\+ \?x1 \}", case.query)
        if not match:
            raise ValueError("unexpected closed path")
        # The support of a nonempty return is exactly the support of a
        # return of length >= 3. Repeat any shorter closed walk to reach 3.
        # HdtClosed counts the two prefix witnesses. Collapse them below.
        p = match[1]
        return "HdtClosed", [b"SELECT * WHERE { ?x1 (%s/%s/(%s)+) ?x1 }" % (p, p, p)]
    if case.key != "c2rpqs/222":
        raise ValueError("unexpected query")
    # Check the entire frozen shape before rewriting the four alternative
    # arms. Consecutive links still bind a fresh, hidden sequence variable.
    p, q, t, u, a, b = dict.fromkeys(re.findall(rb"<[^<>\s]+>", case.query))
    bound = b"?x1 (" + t + b"/(" + u + b")*) " + a + b" . "
    links = b"?x1 " + p + b" ?x2 . ?x1 " + q + b" ?x3 . "
    arm = alternatives = p
    branches = []
    for length in range(1, 5):
        if length > 1:
            arm = b"(" + arm + b"/" + p + b")"
            alternatives = b"(" + alternatives + b"|" + arm + b")"
        branches.append(b"SELECT * WHERE { ?x1 " + arm + b" " + b + b" . " + bound + links + b"}")
    expected = b"SELECT * WHERE { " + links + bound + b"?x1 " + alternatives + b" " + b + b" .  }"
    if case.query != expected:
        raise ValueError("unexpected alternative")
    return "HdtSupport", branches


def combine(wire, variables, parts, closed):
    """Merge branch bags over one stable, role-aware HDT term namespace."""
    if parts == 1 and not closed:
        return read_bag(wire, variables)
    header = b"H " + b" ".join(v.encode() for v in sorted(variables)) + b"\n"
    all_rows, dictionary = [], {}
    for _ in range(parts):
        if wire.readline() != header:
            raise ValueError("unexpected variables")
        rows, terms = [], {}
        for raw in wire:
            if raw.startswith(b"R ") and not terms:
                rows.append(raw)
            elif raw.startswith(b"D "):
                _, key, value = raw.split()
                if key in terms or dictionary.setdefault(key, value) != value:
                    raise ValueError("inconsistent term")
                terms[key] = value
            elif raw == b"E %d\n" % len(rows):
                break
            else:
                raise ValueError("invalid reference wire")
        else:
            raise ValueError("truncated reference")
        if {x for row in rows for x in row.split()[1:]} != terms.keys():
            raise ValueError("incomplete branch dictionary")
        all_rows.extend(rows)
    if closed:
        all_rows = sorted(set(all_rows))
    merged = io.BytesIO(header + b"".join(all_rows)
                        + b"".join(b"D %s %s\n" % item for item in dictionary.items())
                        + b"E %d\n" % len(all_rows))
    answer = read_bag(merged, variables)
    if merged.read():
        raise ValueError("unexpected merged data")
    return answer


def compute(args):
    pool = {case.key: case for case in cases(args.source, "full")}
    selected = [pool[key] for key in args.cases]
    evidence = manifest(selected, "ordinal-extra-v1")
    evidence.update(hdt.identity(args))
    evidence["index_sha256"] = hdt.verify_index(args.index, evidence["hdt_sha256"])
    plan = mapping(WD / "variant.json", evidence)
    source = [WD / "jena/HdtVariant.java", HERE / "HdtSupport.java", HERE / "HdtClosed.java"]
    evidence["sources"] = {f.name: digest(f.read_bytes()) for f in [*source, Path(__file__), HERE / "closure_check.py"]}
    evidence["java"] = subprocess.check_output([args.java, "-version"], text=True,
                                                stderr=subprocess.STDOUT).splitlines()[0]
    evidence["engine"] = "HDT linked joins, alternative bag union and closed-walk support"
    evidence["answers"] = {}
    with tempfile.TemporaryDirectory(prefix="ordinal-reference-") as scratch:
        command = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", command[-1], "-d", scratch, *source], check=True)
        command[-1] = scratch + os.pathsep + command[-1]
        for case in selected:
            checker, branches = expand(case)
            run = [*command, checker, args.store, str(args.expected_triples), "-", "-",
                   str(args.expected_subjects), args.index / "reverse.foq", *plan]
            with tempfile.TemporaryFile() as wire:
                subprocess.run(run, input=b"\n".join(branches) + b"\n", stdout=wire, check=True, timeout=args.timeout)
                wire.seek(0)
                answer = combine(wire, case.variables, len(branches), checker == "HdtClosed")
                if wire.read():
                    raise ValueError("extra reference data")
                evidence["answers"][case.key] = answer
                print(case.key, answer, flush=True)
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=180)
    keys = ("paths/652", "paths/645", "c2rpqs/222")
    parser.add_argument("--cases", choices=keys, nargs="+", default=keys)
    args = parser.parse_args()
    hdt.validate(parser, args)
    if args.fixture_triples is not None or args.timeout < 1 or not shutil.which("javac"):
        parser.error("use the pinned data and a JDK with a positive timeout")
    report = compute(args)
    with args.output.open("x") as f:
        print(json.dumps(report, indent=2), file=f)
