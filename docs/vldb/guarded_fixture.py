"""Native matched probes and exact scalar checks for generated guarded products."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import guarded_capture as capture, guarded_scope as scope, guarded_score as score
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, mirror, require

INTEGER = "<http://www.w3.org/2001/XMLSchema#integer>"


def graph():
    large = [f"<urn:r> <urn:p> <urn:o{i}>" for i in range(1024)]
    controls = ["<urn:r> <urn:g> <urn:T>", "<urn:t> <urn:q> <urn:o0>",
                "_:a <urn:b> <urn:o0>", "_:a <urn:g> <urn:T>",
                f'<urn:n> <urn:num> "01"^^{INTEGER}', f'<urn:n> <urn:num> "1"^^{INTEGER}',
                f'<urn:k> <urn:num> "1"^^{INTEGER}']
    return "".join(atom + " .\n" for atom in large + controls).encode()


def samples():
    for n in (2, 6, 7, 12, 13):
        atoms = [f"?x{2*i} <urn:p> ?x{2*i+1}" for i in range(n)]
        atoms.append("?x0 <urn:g> <urn:T>")
        yield f"power_{n}", atoms, 1024**n
        if n == 13:
            for label, zero in (("absent", "?x90 <urn:missing> ?x91"), ("known", "?x90 <urn:p> <urn:r>")):
                yield f"first_{label}", [zero, *atoms], 0
                yield f"last_{label}", [*atoms, zero], 0
    group = "?x7 <urn:p> ?x8"
    guard = "?x0 <urn:g> <urn:T>"
    yield "duplicate", [guard, guard, group], 2048
    yield "reverse", ["?x1 <urn:p> ?x0", "<urn:t> <urn:q> ?x0", group], 1024
    yield "blank", ["?x0 <urn:b> <urn:o0>", guard, group], 1024
    for lexical, n in (("01", 2), ("1", 3)):
        yield f"integer_{lexical}", [f'?x0 <urn:num> "{lexical}"^^{INTEGER}', "?x0 <urn:num> ?x1", group], n*1024
    yield "multiple_leaves", ["?x0 <urn:num> ?x1", "?x0 <urn:num> ?x2", group], 5*1024


def queries():
    for name, atoms, expected in samples():
        source = ("SELECT * WHERE { " + " . ".join(atoms) + " }").encode()
        shape = scope.classify(source)
        require((shape is None) == (name == "multiple_leaves"))
        yield scope.Request(name, mirror(source), shape, "generated", expected, True)


def exercise(loader, worker, private):
    private.mkdir(mode=0o700)
    items = list(queries())
    meter, rows, answers = Meter(), [], {}
    tool = release(worker, "wdbench-ids", capture.REVISION)
    with build(loader, graph()) as (store, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (p, mode) in enumerate(capture.tasks(items)):
            target = private / str(i)
            packet = attempt(worker / "wdbench-ids", store, target, mode, p, meter, pool,
                             source["triples"], capture.settings)
            path = target / "raw.json"
            write(path, packet)
            r = score.score(target, score.read(path), p, mode)
            answers[p.query, mode] = r
            rows.append(dict(case=p.key, mode=mode, bits=p.lower.bit_length(),
                             fits=p.lower.bit_length() <= (64 if mode == "direct" else 128),
                             answer=score.witness(p, r), route=r["route"], probes=r.get("work"),
                             shutdown=r.get("shutdown"), peak=(r.get("memory") or {}).get("peak_reserved_bytes")))
    require(release(worker, "wdbench-ids", capture.REVISION) == tool)
    comparisons = Counter(score.comparison(*(answers[p.query, mode] for mode in capture.MODES)) for p in items)
    return dict(worker=tool, source=source, attempts=rows, answers=Counter(r["answer"] for r in rows),
                transcript=digest(encoded(rows)), comparisons=comparisons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("loader", "worker", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, exercise(args.loader, args.worker, args.private))
