"""Cross-check direct bags and all coefficient masks on a small generated graph."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from math import prod
from pathlib import Path
from types import SimpleNamespace

from . import assignments, branch_scan, coefficients, diagnosis, independent, selection
from ..cardinality import java
from ..wildcard import model, oracle
from ..wildcard.chain_receipts import Bound
from factor_compressed_trials import attempt, order
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, mirror, parse, require


def term(name):
    return f"<urn:{name}>".encode()


def graph():
    triples = [
        ("a", "tag", "ok"), ("b", "tag", "ok"), ("c", "tag", "ok"), ("d", "tag", "ok"), ("a", "tag", "alt"),
        ("a", "p", "m"), ("a", "p", "n"), ("b", "p", "m"), ("a", "r", "m"), ("c", "r", "n"), ("c", "r", "o"),
        ("m", "q", "u"), ("m", "q", "v"), ("o", "q", "w"), ("other", "q", "u"), ("m", "one", "m"),
        ("m", "h", "u"), ("n", "h", "u"), ("o", "h", "v"), ("o", "h", "w"), ("o", "h", "z"),
    ]
    data = {tuple(map(term, row)) for row in triples}
    for lex in (b'"01"', b'"1"'):
        data.add((term("b"), term("literal"), lex + b"^^<http://www.w3.org/2001/XMLSchema#integer>"))
    data.update([(term("c"), term("node"), b"_:k"), (b"_:k", term("q"), term("u")),
                 (b"_:k", term("q"), term("w"))])
    return data


def cases():
    x, y, z, u, v, w, t, k = (f"?x{i}".encode() for i in range(8))
    base = x, term("tag"), term("ok")
    p, q = (x, term("p"), y), (y, term("q"), z)
    r, h = (x, term("r"), u), (u, term("h"), v)
    missing = x, term("missing"), w
    suffix = w, term("q"), t
    yield "four_masks", base, [p, r, h, q]
    yield "interleaved", base, [p, r, q, h]
    yield "reversed_order", base, [r, h, p, q]
    yield "distinct_slots", base, [p, (x, term("p"), u), q, (u, term("q"), v)]
    yield "three", base, [p, r, missing, q, h, suffix]
    yield "all_missing", base, [(x, term("unseen"), y), q, missing, suffix]
    yield "leaf", base, [p, (x, term("literal"), k), q, r, h]
    yield "objects", base, [p, r, (x, term("literal"), w), suffix, h, q]
    yield "shared_blank", base, [(x, term("node"), w), p, suffix, q]
    yield "unknown_tail", base, [p, (y, term("absent"), z)]
    yield "unknown_both", base, [missing, (w, term("absent"), t)]
    yield "one_tail", base, [p, (y, term("one"), z)]
    yield "all_roles", base, [p, (y, term("p"), z)]
    yield "zero", (x, term("tag"), term("unseen")), [p, r, h, q]
    yield "root_degree", (x, term("tag"), k), [p, r, h, q]


@dataclass(frozen=True)
class Example:
    request: selection.Check
    count: int
    tails: tuple
    projected: list
    corrected: list

    def reference(self):
        projection = dict(cells=self.projected, lower=coefficients.counted(self.projected, self.tails),
                          upper=sum(self.projected) * prod(max(1, t) for t in self.tails))
        return Bound("fixture", self.count, self.count, projection)

    def job(self):
        item = self.request
        return assignments.Job(item.key, mirror(item.query), item.branches, 1, item.leaves, False)


def example(name, base, arms, data):
    text = model.select([base], arms)
    shape = model.recognize(text)
    predicates = selection.shape(SimpleNamespace(query=text), shape)
    require(predicates)
    n = len(shape.chains)
    job = selection.Check(name, text, n, len(shape.private), predicates, "controls")
    first = [edge for edge, _ in shape.chains]
    rest = {s: (s, p, o) for ((s, p, o),), _ in parse(text)[1] if s != base[0]}
    tails = tuple(sum(rel == rest[y][1] for _, rel, _ in data) for _, _, y in first)

    # For a given mask make each active link mandatory and omit
    # each missing continuation. Keep only mappings where every
    # omitted parent is genuinely unbound. This constructs the two
    # coefficient vectors by explicit joins, without degree formulas.
    a, b = [], []
    for mask in range(1 << n):
        required, optional = [base], list(shape.private)
        missing, active = [], []
        for i, atom in enumerate(first):
            child = atom[2]
            if mask & (1 << i):
                required.append(atom)
                active.append(rest[child])
            else:
                optional.append(atom)
                missing.append(child)
        for row, extra in ((a, []), (b, active)):
            answers = oracle.matches(model.select(required, optional + extra), data)
            row.append(sum(all(v not in binding for v in missing) for binding in answers))
    total = len(oracle.matches(text, data))
    coefficients.valid(a, b, tails)
    require(total == coefficients.counted(b, tails))
    return Example(job, total, tails, a, b)

def payload():
    data = graph()
    lines = b"".join(b" ".join(t) + b" .\n" for t in sorted(data))
    cases_by_name = {name: example(name, base, arms, data) for name, base, arms in cases()}
    require(len(cases_by_name) == 15)
    return lines, cases_by_name


def expectations():
    lines, items = payload()
    return dict(graph=digest(lines), triples=lines.count(b"\n"),
                cases={k: dict(query=digest(e.request.query), count=e.count, tails=e.tails, projected=e.projected,
                               coefficients=e.corrected) for k, e in items.items()})


def reference(tool, folder):
    folder.mkdir(mode=0o700)
    lines, items = payload()
    source = folder / "source.nt"
    source.write_bytes(lines)
    hdt = folder / "tiny.hdt"
    runtime = branch_scan.compile_runner(tool, folder)
    java.execute(folder, "tiny", [*runtime, "TinyHdt", source, hdt])
    jobs = [e.request for e in items.values()]
    raw = java.execute(folder, "coefficients", [*runtime, "HdtBranchSizes", hdt, str(len(graph())), "fixture"],
                       selection.payload(jobs))
    graph_stats, _ = independent.header(raw, "fixture")
    require(graph_stats["triples"] == len(graph()))
    verified = independent.decode(raw, jobs, {k: e.reference() for k, e in items.items()},
                                  {k: e.tails for k, e in items.items()})
    for name, result in verified.items():
        require(result.count == items[name].count and result.coefficients == items[name].corrected)
    return dict(graph=graph_stats, fixture=digest(encoded(expectations())), verified=len(items), raw=digest(raw))


def native(loader, worker, revision, folder):
    folder.mkdir(mode=0o700)
    source, items = payload()
    tool = release(worker, "wdbench-ids", revision)
    meter = Meter()
    records = []
    with build(loader, source) as (store, receipt), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (_, mode, job) in enumerate(order([e.job() for e in items.values()], ("off", "chains"))):
            path = folder / str(i)
            record = attempt(worker / "wdbench-ids", store, path, mode, job, meter, pool,
                             receipt["triples"], assignments.settings)
            write(path / "raw.json", record)
            item = items[job.key]
            row = diagnosis.verify(path, mode, job, record, item.reference(), {job.key: item.tails}, {})
            require(row["answer"] == "exact" and row["status"] == "ok")
            require(row["selection"] == ("accepted" if mode == "chains" else "ordinary"))
            if mode == "chains":
                require(row["coefficients"] == digest(encoded(item.corrected)))
                require(row["support"] in {"at_floor", "above_floor"})
            records.append((job.key, mode, row["selection"], row["number"], row.get("logical")))
    require(tool == release(worker, "wdbench-ids", revision))
    return dict(worker=tool, fixture=digest(encoded(expectations())), verified=len(records),
                loader=receipt["loader"], graph=receipt["graph"], raw=digest(encoded(records)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("expected", "native", "reference"))
    parser.add_argument("output", type=Path)
    for field in ("private", "loader", "worker", "tool"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.mode == "reference":
        record = reference(args.tool, args.private)
    elif args.mode == "native":
        record = native(args.loader, args.worker, args.revision, args.private)
    else:
        record = expectations()
    write(args.output, record)
