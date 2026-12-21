"""Rebind every pinned OPTIONAL syntax tree to four generated and disjoint RDF graphs."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from budget_report import finish, validate
from factor_diagnostic import encoded, write
from factor_hdt_capture import choose
from factor_hdt_fixture import document, iri
from factor_hdt_oracle import Dataset, ask, compile_worker, interpreter, jvm, verify
from factor_panel import LIMITS, Trial, build, release, run
from factor_scope import digest, mirror, parse, require, variables
from run import ISOLATED_BNODES, check_body, unique_object
from worker import deadline, embedded, session

VARIANTS = ("absent", "mandatory", "repeated", "partial")
NATIVE = "09689f67fdbb7281f0d06e391067beb90e9215e9"


@dataclass(frozen=True)
class Case:
    query: bytes
    tag: str
    columns: tuple
    facts: frozenset


def generated(item, rank, variant):
    """Preserve repeated IRIs and variable incidence, separating every generated predicate."""
    require(variant in VARIANTS)
    ns = f"urn:transfer:{rank}:{variant}:".encode()
    names = {}

    def rename(match):
        term = match[0]
        return names.setdefault(term, b"<" + ns + b"c" + str(len(names)).encode() + b">")

    text = re.sub(rb"<[^<>]+>", rename, item.query)
    required, arms = parse(text)
    all_atoms = required + [a for group, _ in arms for a in group]
    require(all(t.startswith(b"?") or t.startswith(b"<" + ns) for atom in all_atoms for t in atom))
    require(all(p.startswith(b"<" + ns) for _, p, _ in all_atoms))
    permanent = {v for atom in required for v in variables(atom)}

    def ground(atom, root, witness):
        def value(term):
            if not term.startswith(b"?"):
                return term
            val = root if term in permanent else witness
            return b"<" + ns + term[1:] + b":" + str(val).encode() + b">"
        return tuple(map(value, atom))

    facts = set()
    if variant != "absent":
        for root in (0, 1):
            facts.update(ground(atom, root, root) for atom in required)
    for j, (group, nested) in enumerate(arms):
        require(not nested)
        if variant == "repeated":
            for i in range(2 if j == 0 else 1):
                facts.update(ground(atom, 0, i + 2) for atom in group)
        elif variant == "partial":
            facts.update(ground(atom, 0, 0) for atom in group)
            facts.update(ground(atom, 1, 1) for atom in group[:-1])
    return Case(text, variant, item.variables, frozenset(facts))


def explicit(item):
    """Form each BGP relation separately, then perform compatible left joins."""
    def matches(atom):
        for fact in item.facts:
            binding = {}
            for term, value in zip(atom, fact, strict=True):
                if term.startswith(b"?"):
                    binding.setdefault(term, value)
                if binding.get(term, term) != value:
                    break
            else:
                yield binding

    def combine(left, right, optional):
        rows = []
        for a in left:
            before = len(rows)
            for b in right:
                if all(a[k] == b[k] for k in a.keys() & b.keys()):
                    rows.append(a | b)
            if optional and before == len(rows):
                rows.append(a)
        return rows

    def table(atoms):
        rows = [{}]
        for atom in atoms:
            rows = combine(rows, list(matches(atom)), False)
        return rows

    required, arms = parse(item.query)
    rows = table(required)
    for group, _ in arms:
        rows = combine(rows, table(group), True)
    bindings = [{k[1:].decode(): iri(v[1:-1].decode()) for k, v in row.items()} for row in rows]
    return document(list(item.columns), bindings)


def checked(answer, columns):
    rows = answer["results"]["bindings"]
    result = check_body(encoded(answer), set(columns), 100_000, len(rows))
    require(result["status"] == "ok")
    return result


def controls(item):
    """Remove the private OPTIONAL columns after evaluation, retaining every witness."""
    answer = explicit(item)
    rows = answer["results"]["bindings"]
    mandatory, _ = parse(item.query)
    keys = sorted({v for a in mandatory for v in variables(a)})
    columns = tuple(v[1:].decode() for v in keys)
    require(set(columns) < set(item.columns) and all(set(columns) <= row.keys() for row in rows))
    projected = [{v: row[v] for v in columns} for row in rows]
    duplicates = len(rows) - len({encoded(row) for row in projected})
    counts = Counter(rows_with_unbound=sum(len(row) < len(item.columns) for row in rows),
                     duplicated_projects=int(duplicates > 0), excess_projected_rows=duplicates)
    query = item.query.replace(b"SELECT *", b"SELECT " + b" ".join(keys), 1)
    case = replace(item, query=query, columns=columns)
    projection = checked(document(list(columns), projected), columns)
    return checked(answer, item.columns), (case, projection), counts


def bootstrap(items, folder, program):
    facts = set().union(*(item.facts for item in items))
    count = len(facts)
    subjects = len({s for s, _, _ in facts})
    require(count == sum(len(item.facts) for item in items))
    body = b"".join(b" ".join(row) + b" .\n" for row in sorted(facts))
    nt, graph, index = (folder / f"test.{suffix}" for suffix in ("nt", "hdt", "foq"))
    nt.write_bytes(body)
    subprocess.run([*program, "TinyHdt", nt, graph], check=True, timeout=30, capture_output=True)
    subprocess.run([*program, "HdtIndex", graph, index, str(count), str(subjects), str(1 << 20)],
                   check=True, timeout=30, capture_output=True)
    return body, Dataset(graph, index, count, subjects)


def arq(cases, program, dataset, folder):
    command = [*program, "HdtReference", dataset.file, "10000", "100000", str(32 << 20),
               str(dataset.subjects), dataset.index]
    with (folder / "arq.log").open("xb") as log, subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as worker:
        try:
            with deadline(60):
                require(worker.stdout.readline(128) == f"ready {dataset.triples}\n".encode())
            for item, expected in cases:
                with deadline(20):
                    reply, body = embedded(worker, item.query, 32 << 20, "jena")
                require(reply["status"] == "ok")
                observed = check_body(body, set(item.columns), 100_000, reply["jena_rows"], ISOLATED_BNODES)
                require(observed == expected)
            worker.stdin.close()
            require(worker.wait(timeout=10) == 0)
        finally:
            if worker.poll() is None:
                worker.kill()


def embedded_bags(cases, binary, graph, count, folder):
    trace = folder / "native"
    trace.touch(exist_ok=False)
    args = SimpleNamespace(**LIMITS, store=graph, expected_triples=count, arm="off", folder=folder, trace=trace)
    with ThreadPoolExecutor(max_workers=1) as pool, session("ids", binary, args, Trial) as worker:
        for item, expected in cases:
            reply, body = worker.monitored(item.query, pool)
            require(reply["status"] == "ok")
            observed = check_body(body, set(item.columns), LIMITS["max_rows"], reply["id_rows"], ISOLATED_BNODES)
            require(observed == expected)
        finish(worker)
        require(worker.starts == 1)
    reports = (folder / "budget-1").read_bytes().splitlines()
    require(len(reports) == len(cases))
    for n, raw in enumerate(reports, 1):
        validate(json.loads(raw, object_pairs_hook=unique_object), n, LIMITS["memory_mb"])


def compare(checkout, receipts, tool, loader, worker, folder):
    templates = list(choose(checkout, receipts))
    items = [generated(item, i, tag) for i, item in enumerate(templates) for tag in VARIANTS]
    answers, projects = [], []
    by_shape = {tag: Counter() for tag in VARIANTS}
    for item in items:
        expected, projection, counts = controls(item)
        answers.append((item, expected))
        projects.append(projection)
        by_shape[item.tag].update(counts)
    cp = compile_worker(tool, folder)
    program = jvm(cp, folder)
    body, dataset = bootstrap(items, folder, program)
    with interpreter(dataset, cp, folder) as raw:
        for item, expected in answers:
            reply = verify(*ask(raw, item.query), set(item.columns))
            require(reply["bag_status"] == "ok" and reply["bag"] == expected)
    arq(answers + projects, program, dataset, folder)
    stamp = release(worker, "wdbench-ids", NATIVE)
    with build(loader, body) as (store, identity):
        require(dataset.triples == identity["triples"])
        binary = worker / "wdbench-ids"
        embedded_bags(answers + projects, binary, store, dataset.triples, folder)
        jobs = [(mirror(item.query), expected["typed"][0]) for item, expected in answers]
        proof = run(binary, store, dataset.triples, "direct", jobs)
    require(len(proof) == len(answers) and all(row["status"] == "ok" and row["plan"] for row in proof))
    require(stamp == release(worker, "wdbench-ids", NATIVE))
    for (item, checked), row in zip(answers, proof, strict=True):
        n = checked["typed"][0]
        by_shape[item.tag].update(requests=1, rows=n, empty=int(n == 0), active=int(bool(row["plan"])))
    return dict(source_templates=len(templates), worker=stamp, graph=digest(body), triples=dataset.triples,
                loader=identity["loader"], projected=len(projects),
                projected_bags=digest(encoded([result["typed"] for _, result in projects])),
                controls=by_shape, complete=len(answers),
                queries=digest(encoded([digest(item.query) for item in items])),
                bags=digest(encoded([result["typed"] for _, result in answers])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "receipts", "tool", "loader", "worker", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        value = compare(args.checkout, args.receipts, args.tool, args.loader, args.worker, Path(tmp))
    write(args.output, value)
