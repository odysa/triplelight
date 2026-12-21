"""Cross-check all frozen path shapes and exhaust the diagonal assignments on small ARQ graphs."""

import argparse
from collections import Counter
from itertools import product
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from ..rescore import BENCH
from . import columns, identity
from audit_pack import parse, require
from factor_diagnostic import encoded, write
from factor_hdt_oracle import provenance
from factor_scope import MANIFEST, digest, pinned
from worker import deadline, embedded

JAVA = columns.ROOT / "Identity.java"
RUNNER = BENCH / "vldb/sp2/Sp2Reference.java"
P, Q = "<http://e/p>", "<http://e/q>"
DOMAIN = (("uri", "http://e/a"), ("uri", "http://e/b"), ("uri", "http://e/c"),
          ("bnode", "_"), ("literal", "literal"))
SMALL = '<http://e/a> <http://e/domain> <http://e/b>, "literal", _:b . _:b <http://e/domain> <http://e/c> .'
EXTRA = (f'<http://e/a> {P} <http://e/a>, <http://e/b> . _:b {Q} "literal" . '
         f'<http://e/b> {P} <http://e/c> . <http://e/c> {Q} <http://e/b> .')


def samples():
    atoms = (P, Q + "?", P + "*", P + "+", "^" + Q + "*")
    terms = [*atoms, f"({P}*|{P}*)", f"({Q}?)+", f"({P}*|{P}*)*", f"({P}*|{P}*)?"]
    for a, b in product(atoms, repeat=2):
        terms.extend((f"({a}|{b})", f"({a}/{b})", f"({a}|{b})+", f"({a}|{b})?", f"^({a}|{b})"))
    for right in ("?x1", "?x2"):
        for path in terms:
            yield f"SELECT * WHERE {{ ?x1 {path} {right} }}".encode(), True
    doubled = f"({P}*|{Q}?)"
    left = f"?x1 {doubled} ?x2"
    for suffix in (f"{left} .", f"?x2 {doubled} ?x3 .", f"?x3 {doubled} ?x4 .",
                   f"?x2 {P}* ?x3 . ?x3 {Q}? ?x1 .", f"?x3 {P}* ?x4 . ?x2 {Q}? ?x3 .",
                   f"OPTIONAL {{ ?x1 {P} ?x3 }}", f"OPTIONAL {{ ?x1 {P} ?x3 OPTIONAL {{ ?x3 {Q} ?x4 }} }}",
                   f"OPTIONAL {{ ?x1 {P} ?x3 }} OPTIONAL {{ ?x3 {Q} ?x4 }}"):
        yield f"SELECT * WHERE {{ {left} . {suffix} }}".encode(), True
    for body in (f"?x1 (!{P})* ?x2", f"?x1 {P}* <http://e/a>", "?x1 ?x2 ?x3"):
        yield f"SELECT * WHERE {{ {body} }}".encode(), False


def term(cell):
    if cell["type"] == "bnode":
        return "bnode", "_"
    return cell["type"], cell["value"]


def inspect(rule, body, exact, domain):
    count = Counter()
    groups = rule.components()
    for row in body:
        if groups and all(all(row[v] == row[g[0]] for v in g) for g in groups):
            count[tuple(term(row[g[0]]) for g in groups)] += 1
    if groups:
        expected = set(product(domain, repeat=len(groups)))
        if count.keys() != expected or any(n < rule.weight() for n in count.values()):
            return "missing_identity"
    if exact and len(body) != rule.lower(len(domain)):
        return "not_tight"
    return "verified"


def run_fixture(program, work, items, variant):
    graph = work / "small.ttl"
    content, size = {"empty": ("", 0), "sparse": (SMALL, 4), "rich": (SMALL + " " + EXTRA, 9)}[variant]
    graph.write_text(content)
    signatures = []
    summary = Counter()
    cmd = [*program, "Sp2Reference", graph, "5"]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as jvm:
        try:
            with deadline(60):
                require(jvm.stdout.readline(64).strip() == f"ready {size}".encode(), "graph mismatch")
            for query, exact in items:
                rule = identity.parse(query)
                with deadline(10):
                    reply, body = embedded(jvm, query, 1 << 20, "jena")
                result = reply["status"]
                n = None
                if result == "ok":
                    rows = parse(body)["results"]["bindings"]
                    n = len(rows)
                    result = inspect(rule, rows, exact and variant != "rich", DOMAIN if size else ())
                signatures.append((digest(query), n, result))
                summary[result] += 1
            jvm.stdin.close()
            require(jvm.wait(timeout=10) == 0, "ARQ exit")
        finally:
            if jvm.poll() is None:
                jvm.kill()
    return dict(assigned=len(items), status=summary, signatures=digest(encoded(signatures)))


def signs(items):
    return b"".join((identity.parse(q).signature() + "\n").encode() for q in items)


def verify(checkout, tool):
    _, jars = provenance()
    require({str(p.relative_to(tool)): digest(p.read_bytes()) for p in (tool / "lib").glob("*.jar")} == jars,
            "unexpected jars")
    cases = pinned(checkout)
    columns.frozen(cases)
    queries = [c.query for c in cases if c.category in ("paths", "c2rpqs")]
    fixtures = list(samples())
    combined = queries + [q for q, _ in fixtures]
    with TemporaryDirectory() as temp:
        root = Path(temp)
        cp = str(tool / "lib" / "*")
        command = ["javac", "--release", "17", "-d", temp, "-cp", cp, JAVA, RUNNER]
        subprocess.run(command, timeout=60, check=True, capture_output=True)
        program = ["java", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx256m",
                   "-cp", temp + os.pathsep + cp]
        source = b"".join(q + b"\n" for q in combined)
        observed = subprocess.run([*program, "Identity"], input=source, capture_output=True, timeout=90, check=True).stdout
        require(observed == signs(combined), "syntax readers disagree")
        panels = {name: run_fixture(program, root, fixtures, name) for name in ("empty", "sparse", "rich")}
    return dict(frozen=len(queries), manifest=MANIFEST, syntax=digest(signs(queries)), fixture=panels,
                combined=digest(observed), jars=digest(encoded(jars)), reader=digest(JAVA.read_bytes()),
                evaluator=digest(RUNNER.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "tool", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, verify(args.checkout, args.tool))
