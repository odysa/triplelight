"""Generated chain controls with explicit original bags and fresh native processes."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import charge, experiment, fixture, model, oracle
from audit_pack import uint
from factor_compressed_receipts import read, scalar
from factor_compressed_trials import attempt, order
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, mirror, require

MODES = (*experiment.PRIMARY, "off", "packed")
X, Y, Z = oracle.X, oracle.Y, oracle.Z


def term(value):
    return f"<https://example.org/{value}>".encode()


@dataclass(frozen=True)
class Example:
    key: str
    query: bytes
    count: int


def blocks():
    """Independent sparse and heavy roles, with both outcomes of the race."""
    yield "global_only", [1, 2], [(3, 5)], [(5, z) for z in range(1, 114)]
    yield "heavy", range(1, 65), [(x, 7) for x in range(1, 129)], [(7, z) for z in range(1, 33)]
    yield "late", [1, 2], [(1, 3), (1, 4), (2, 5)], [(3, 1), (3, 2)]
    yield "rare", [1], [(1, y) for y in range(1, 257)], [(1, 3), (1, 4)]
    yield "many_owners", [1], [(1, 1), (1, 2)], [(y, 1) for y in range(1, 257)]
    yield "two_light", [1], [(1, y) for y in range(1, 257)], [(1, 1), (2, 2)]
    yield "tie", [1], [(1, 1), (1, 2)], [(1, 3), (2, 4)]
    yield "empty", [], [(1, 1)], [(1, 1), (1, 2)]
    yield "missing_tail", [1, 2], [(1, 1), (1, 2)], []
    yield "missing_link", [1, 2], [], [(1, 1), (1, 2)]


def corpus():
    graph, questions = set(fixture.GRAPH), {}
    for name, text in oracle.examples():
        if name not in ("long", "interleaved"):
            questions[name] = text

    for name, roots, edges, continuations in blocks():
        key, link, tail = (term(name + suffix) for suffix in ("_k", "_p", "_q"))
        items = {(term(x), key, oracle.C) for x in roots}
        items.update((term(x), link, term(y)) for x, y in edges)
        items.update((term(y), tail, term(z)) for y, z in continuations)
        graph.update(items)
        questions[name] = model.select([(X, key, oracle.C)], [(X, link, Y), (Y, tail, Z)])

    link = term("typed")
    datatype = b"^^<http://www.w3.org/2001/XMLSchema#integer>"
    for owner, lexical in [(oracle.A, b'"01"'), (oracle.B, b'"1"'), (oracle.C, b'"1"')]:
        graph.add((owner, link, lexical + datatype))
    questions["lexical"] = model.select([(X, oracle.K, oracle.C)], [(X, link, Y), (Z, link, Y)])
    link, tail = term("blank"), term("end")
    graph.update([(oracle.A, link, b"_:node"), (b"_:node", tail, term(1)), (b"_:node", tail, term(2))])
    questions["blank"] = model.select([(X, oracle.K, oracle.C)], [(X, link, Y), (Y, tail, Z)])

    lines = b"".join(b" ".join(t) + b" .\n" for t in sorted(graph))
    jobs = []
    for key, text in questions.items():
        source = model.recognize(text)
        require(source is not None and len(source.chains) == len(source.chains[0][1]) == 1)
        jobs.append(Example(key, mirror(text), len(oracle.matches(text, graph))))
    return lines, jobs


def expectations():
    lines, jobs = corpus()
    return dict(graph=digest(lines), triples=lines.count(b"\n"),
                questions=digest(encoded([(j.key, digest(j.query)) for j in jobs])),
                counts={j.key: j.count for j in jobs}, modes=list(MODES))


def inspect(path, packet, item, mode):
    require(packet["mode"] == mode and packet["query"] == digest(item.query))
    reply, shutdown = packet["reply"], packet["shutdown"]
    ledger = experiment.memory(path, shutdown)
    verdict = "unavailable"
    if reply["status"] == "ok" and shutdown == "complete":
        value = scalar(bytes.fromhex(packet["body"]))
        single = uint(reply["id_rows"]) and reply["id_rows"] == 1
        verdict = "match" if value == item.count and single else "mismatch"
    route, work = charge.trace((path / "trace").read_bytes(), mode)
    return dict(case=item.key, mode=mode, status=reply["status"], shutdown=shutdown,
                route=route, work=work, answer=verdict,
                peak=(ledger or {}).get("peak_reserved_bytes"))


def exercise(loader, worker, revision, folder):
    lines, items = corpus()
    folder.mkdir(mode=0o700)
    tool = release(worker, "wdbench-ids", revision)
    crew = Meter()
    with build(loader, lines) as (store, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (_, mode, job) in enumerate(order(items, MODES)):
            path = folder / str(i)
            record = attempt(worker / "wdbench-ids", store, path, mode, job, crew, pool,
                             source["triples"], experiment.settings)
            write(path / "raw.json", record)
    require(tool == release(worker, "wdbench-ids", revision))
    attempts = {}
    for i, (_, mode, job) in enumerate(order(items, MODES)):
        path = folder / str(i)
        attempts[job.key, mode] = inspect(path, read(path / "raw.json"), job, mode)
    prices = {}
    for job in items:
        candidates = [attempts[job.key, tag] for tag in experiment.PRIMARY]
        if all(r["route"] == "accepted" and r["answer"] == "match" for r in candidates):
            prices[job.key] = charge.coupled(*(item["work"] for item in candidates))
    results = list(attempts.values())
    return dict(worker=tool, source=source, attempts=results, answers=Counter(r["answer"] for r in results),
                prices=prices, transcript=digest(encoded(results)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for name in ("worker", "loader", "private"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.worker is None:
        require(args.private is args.loader is args.revision is None)
        write(args.output, expectations())
    else:
        write(args.output, exercise(args.loader, args.worker, args.revision, args.private))
