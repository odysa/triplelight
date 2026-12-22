"""Independent SELECTs over a mandatory BGP in top-level and nested right scopes."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from . import diagonal_fixture as disk, diagonal_score as history, mandatory_panel as trial, mandatory_review
from .injection import matrix_arq, matrix_probe
from factor_compressed_receipts import read
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, require
from run_queries import canonical


def graph():
    triples = [
        ("a", "p", "r"), ("b", "p", "s"), ("a", "link", "s"),
        ("a", "k", "v"), ("s", "j", "w"), ("r", "j", "other"),
        ("a", "out", "x"), ("a", "out", "y"), ("a", "left", "flag"), ("b", "left", "flag"),
        ("x", "rev", "a"), ("y", "rev", "b")
    ]
    lines = [f"<https://example.org/{s}> <https://example.org/{p}> <https://example.org/{o}>" for s, p, o in triples]
    lines.extend(f'<https://example.org/{s}> <https://example.org/num> "{n}"^^<{disk.INTEGER}>' for s, n in (("a", "01"), ("b", "1")))
    return "".join(line + " .\n" for line in lines).encode()


def cases():
    dead = "?x :k :v . ?x :p ?z . ?z :j :w"
    live = "?x :k :v . ?x :link ?z . ?z :j :w"
    left = "?x :left :flag"
    private = "?m :left :flag"
    roots = [("a", None), ("b", None)]
    yield "edge", dead, []
    yield "parallel", "?x :p ?z . ?x :link ?z", []
    yield "linked", live, [("a", "s")]
    yield "inverse", "?x :out ?z . ?z :rev ?x", [("a", "x")]
    yield "ground", "?x :k :v . ?x :out ?z . :a :k :w", []
    yield "detached", "?x :k :v . ?x :out ?m . ?z :j :w . ?z :j :other", []
    yield "detached_live", "?x :k :v . ?x :out ?m . ?z :j :w . ?z :j ?v", [("a", "s")] * 2
    yield "duplicates", "?x :k :v . ?x :out ?m . ?x :out ?n", [("a", None)] * 4
    yield "repeated", "?x :k :v . ?x :out ?z . ?x :out ?z", [("a", "x"), ("a", "y")]
    yield "values", "VALUES ?x { :a :a UNDEF } " + live, [("a", "s")] * 3
    yield "right_dead", f"{left} OPTIONAL {{ {dead} }}", roots
    yield "right_live", f"{left} OPTIONAL {{ {live} }}", [("a", "s"), ("b", None)]
    yield "nested_dead", f"{left} OPTIONAL {{ {dead} OPTIONAL {{ ?x :out ?m }} }}", roots
    yield "nested_live", f"{left} OPTIONAL {{ {live} OPTIONAL {{ ?x :out ?m }} }}", [("a", "s")] * 2 + roots[1:]
    child = dead.replace("?x", "?m")
    yield "inner_dead", f"{left} OPTIONAL {{ {private} OPTIONAL {{ {child} }} }}", roots * 2
    yield "free_inner", f"{left} OPTIONAL {{ {private} OPTIONAL {{ {dead} }} }}", roots * 2
    yield "free_match", f"{left} OPTIONAL {{ {private} OPTIONAL {{ {live} }} }}", [("a", "s")] * 2 + roots[1:]
    yield "outer_dead", f"{dead} OPTIONAL {{ {private} OPTIONAL {{ ?m :j ?b }} }}", []
    yield "term", f'?x :k :v . ?x :num "1"^^<{disk.INTEGER}>', []
    yield "term_live", f'?x :k :v . ?x :num "01"^^<{disk.INTEGER}>', [("a", None)]



def lexical_cases():
    base = "?x :k :v . ?x :num ?n"
    n = f'"1"^^<{disk.INTEGER}>'
    yield "same", f"{base} FILTER (sameTerm(?n, {n}))", []
    yield "value", f"{base} FILTER (?n = {n})", [("a", None)]
    yield "reversed", f"?x :num {n} . ?x :k :v", []

def items():
    for name, body, pairs in (*cases(), *lexical_cases()):
        query = f"PREFIX : <https://example.org/> SELECT ?x ?z WHERE {{ {body} }}"
        rows = [{k: dict(type="uri", value=f"https://example.org/{v}") for k, v in zip(("x", "z"), pair, strict=True)
                 if v is not None} for pair in pairs]
        answer = dict(head=dict(vars=["x", "z"]), results=dict(bindings=rows))
        yield disk.Item(name, query.encode(), encoded(answer))

    query = b"PREFIX : <https://example.org/> SELECT ?x ?z WHERE { ?x :num ?z }"
    rows = [dict(x=dict(type="uri", value=f"https://example.org/{k}"),
                 z=dict(type="literal", value=n, datatype=disk.INTEGER)) for k, n in (("a", "01"), ("b", "1"))]
    yield disk.Item("spelling", query, encoded(dict(head=dict(vars=["x", "z"]), results=dict(bindings=rows))))


def independent(tool, folder, sample="extended"):
    records = [(f"case/mandatory/{j.name}/bag", j.query.decode(), json.loads(j.expected)) for j in items()]
    data = graph()
    require(sample in ("draft", "base", "extended"))
    if sample != "extended":
        records = records[:20]
    if sample == "draft":
        data = data.replace(b"https://example.org/", b"urn:")
        records = [(k, q.replace("https://example.org/", "urn:"),
                    json.loads(encoded(r).replace(b"https://example.org/", b"urn:"))) for k, q, r in records]
    results = {}
    for mode, rows in matrix_arq.evaluate(tool, folder, data.count(b"\n"), data, records):
        summary = matrix_probe.tally(rows)
        require(matrix_probe.archives(summary, records) == rows)
        results[mode] = summary
    return dict(graph=digest(data), packet=digest(encoded(records)), matrix=digest(matrix_arq.SOURCE.read_bytes()),
                dependency=matrix_arq.java.PIN, attempts=len(records), settings=results)


def inspect(path, packet, item, mode):
    row = history.observed_attempt(path, packet, item, mode, inspect=mandatory_review.trace)
    agreement = "unavailable"
    if row["status"] == "ok" and row["shutdown"] == "complete":
        ok = disk.compare(bytes.fromhex(packet["body"]), item.expected, packet["reply"]["id_rows"])
        agreement = "match" if ok else "mismatch"
    return dict(case=item.name, mode=mode, expected=canonical(item.expected, False),
                status=row["status"], shutdown=row["shutdown"], agreement=agreement,
                route=row["route"], work=row.get("logical"), peak=(row.get("memory") or {}).get("peak_reserved_bytes"))


def exercise(loader, worker, folder):
    folder.mkdir(mode=0o700)
    tool = release(worker, "wdbench-ids", trial.WORKER)
    meter, rows = Meter(), []
    with build(loader, graph()) as (store, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (_, mode, job) in enumerate(trial.order(list(items()), mandatory_review.MODES)):
            target = folder / str(i)
            packet = attempt(worker / "wdbench-ids", store, target, mode, job, meter, pool,
                             source["triples"], trial.settings)
            write(target / "raw.json", packet)
            rows.append(inspect(target, read(target / "raw.json"), job, mode))
    require(release(worker, "wdbench-ids", trial.WORKER) == tool)
    return dict(worker=tool, source=source, attempts=rows, answers=Counter(r["agreement"] for r in rows),
                transcript=digest(encoded(rows)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    parser.add_argument("output", type=Path)
    for name in ("tool", "worker", "loader"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--sample", choices=("draft", "base", "extended"), default="extended")
    args = parser.parse_args()
    if args.tool:
        write(args.output, independent(args.tool, args.private, args.sample))
    else:
        write(args.output, exercise(args.loader, args.worker, args.private))
