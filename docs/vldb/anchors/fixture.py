"""Exercise duplicate hidden witnesses, fixed-point cycles, RDF identity and refusal recovery."""

import argparse
from pathlib import Path
from types import SimpleNamespace

from . import packet, runner, terms
from ..cardinality import java
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest

INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def graph():
    return f"""<urn:r> <urn:prefix> <urn:m> .
<urn:r> <urn:prefix> <urn:n> .
<urn:s> <urn:prefix> <urn:t> .
<urn:m> <urn:q> <urn:n> .
<urn:m> <urn:q> <urn:t> .
<urn:n> <urn:q> <urn:t> .
<urn:t> <urn:q> <urn:n> .
<urn:r> <urn:leaf> "01"^^<{INTEGER}> .
<urn:r> <urn:leaf> "1"^^<{INTEGER}> .
<urn:r> <urn:leaf> "bleu"@fr .
<urn:s> <urn:leaf> _:blank .
<urn:s> <urn:leaf> <urn:v> .
""".encode()


def uri(name):
    return dict(type="uri", value="urn:" + name)


def leaf_bag():
    axis = [uri(c) for c in "rrs"]
    literals = [dict(type="literal", datatype=INTEGER, value=x) for x in ("01", "1")]
    literals.append({"type": "literal", "value": "bleu", "xml:lang": "fr"})
    return [[x, y] for x in axis for y in
              (literals if x == uri("r") else [uri("v"), dict(type="bnode", value="z")])]


def cases():
    prefix = "?x1 <urn:prefix>/<urn:q>* <urn:t>"
    axis = [uri(c) for c in "rrs"]
    rows = [[x] for x in axis]
    yield prefix, rows
    yield prefix.replace("*", "+"), rows
    yield "?x1 ^<urn:q>+ <urn:m>", [[uri(c)] for c in "nt"]
    yield "?x1 <urn:q>*/<urn:q>* <urn:t>", [[uri(c)] for c in "mmmnntt"]
    yield "<urn:r> <urn:prefix>/(<urn:q>*|<urn:q>*) ?x1", [[uri(c)] for c in "mnntt" * 2]
    yield "?x1 <urn:none>* <urn:absent>", [[uri("absent")]]
    yield "?x1 <urn:none>*/<urn:none>* <urn:absent>", []
    yield "?x1 <urn:q>* <urn:t> . ?x1 <urn:q>* <urn:t>", [[uri(c)] for c in "mnt"]
    leaves = leaf_bag()
    yield "?x1 <urn:leaf> ?x2 . " + prefix, leaves
    yield "?x1 <urn:leaf> ?x2 . " + prefix + " . " + prefix.replace("x1", "x3"), [r + [v] for r in leaves for v in axis]
    yield " . ".join(prefix.replace("x1", f"x{i}") for i in range(1, 9)), None
    yield "<urn:r> <urn:prefix> ?x1", [[uri(c)] for c in "mn"]


def sample():
    jobs, expected = {}, []
    for i, (body, rows) in enumerate(cases()):
        width = 8 if rows is None else len(rows[0]) if rows else 1
        variables = [f"x{i + 1}" for i in range(width)]
        jobs[i] = SimpleNamespace(query=("SELECT * WHERE { " + body + " }").encode(), variables=variables)
        expected.append({"status": "rows"} if rows is None else
                        terms.normalized(variables, [dict(zip(variables, row, strict=True)) for row in rows]))
    return jobs, expected


def run(tool, folder):
    folder.mkdir(mode=0o700)
    runtime = runner.compile_runner(tool, folder)
    nt, hdt = folder / "tiny.nt", folder / "tiny.hdt"
    nt.write_bytes(graph())
    java.execute(folder, "dataset", [*runtime, "TinyHdt", nt, hdt])
    jobs, answers = sample()
    syntax = runner.syntax(folder, runtime, jobs)
    raw = java.execute(folder, "typed", [*runtime, "HdtBindings", hdt, str(len(graph().splitlines())), "fixture"],
                       packet.packet(jobs))
    source, measured = terms.decode(raw, [job.variables for job in jobs.values()])
    results = [{k: v for k, v in record.items() if k != "work"} for record in measured]
    require(results == answers, "generated binding disagreement")
    return dict(graph=source, syntax=syntax, data=digest(graph()), cases=len(jobs), queries=digest(packet.packet(jobs)),
                normalized=digest(encoded(results)), sizes=[rec.get("rows") for rec in results],
                statuses=[rec["status"] for rec in results])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, run(args.tool, args.private))
