"""Independent numeric HDT certificates. Require every known length and every measured marginal."""

from collections import Counter
from dataclasses import dataclass
from math import prod

from . import coefficients
from ..wildcard.charge import decimal
from factor_diagnostic import encoded
from factor_scope import digest, require

LIMITS = {"roots": 1 << 21, "children": 1 << 21, "searches": 20_000_000, "visits": 150_000_000,
          "early_seconds": 25, "later_seconds": 11, "panel_seconds": 510}
STOPS = {"window", "timeout", "searches", "visits", "roots", "children"}


def vector(raw, size):
    values = [decimal(token) for token in raw.split(",")]
    require(len(values) == size)
    return values


@dataclass(frozen=True)
class Answer:
    status: str
    work: dict
    postings: list
    count: int | None = None
    coefficients: list | None = None


def unpack(text, i, job, ref, totals):
    tag, pos, state, value, raw_t, raw_a, raw_b, operations, *meter = text.split()
    require(tag == "R" and pos == str(i) and state in STOPS | {"complete"})
    require(len(meter) == 8 and meter[2:] == ["0"] * 6)
    stats = dict(zip(("searches", "visits"), map(decimal, meter[:2]), strict=True))
    for k, n in stats.items():
        require(n <= LIMITS[k] + int(state == k))
        if state == k:
            require(n == LIMITS[k] + 1)
    if state == "window":
        require(operations == "-" and not any(stats.values()))
        postings = []
    else:
        postings = [tuple(decimal(v) for v in pair.split(":")) for pair in operations.split(",")]
        require(len(postings) == len(job.predicates) and all(len(pair) == 2 for pair in postings))
        incomplete_visit = stats["visits"] - sum(n for _, n in postings)
        require(incomplete_visit == int(state == "visits")
                or (state == "timeout" and incomplete_visit == 1 and stats["visits"] % 4096 == 0))
        require(sum(n for n, _ in postings) >= stats["searches"])
    if state != "complete":
        require({value, raw_t, raw_a, raw_b} == {"-"})
        return Answer(state, stats, postings)
    n = job.branches
    t, a, b = vector(raw_t, n), vector(raw_a, 1 << n), vector(raw_b, 1 << n)
    size = decimal(value)
    require(tuple(t) == totals and a == ref.projection["cells"])
    coefficients.valid(a, b, t)
    require(coefficients.counted(b, t) == size)
    require(ref.projection["lower"] == coefficients.counted(a, t))
    require(ref.projection["upper"] == sum(a) * prod(max(1, v) for v in t))
    require(ref.lower <= size <= ref.upper)
    return Answer(state, stats, postings, size, b)


def header(raw, variant):
    require(raw.endswith(b"\n"))
    lines = raw.decode("ascii").splitlines()
    tag, scope, *counts = lines.pop(0).split()
    require(tag == "G" and scope == variant)
    names = ("triples", "subjects", "predicates", "objects", "shared")
    graph = dict(zip(names, map(decimal, counts), strict=True))
    require(graph["shared"] <= min(graph["subjects"], graph["objects"]))
    return graph, lines


def decode(raw, jobs, refs, tails, expected=None):
    graph, rows = header(raw, "mapped-55" if expected else "fixture")
    if expected is not None:
        require(all(expected[k] == n for k, n in graph.items()))
    require(rows.pop() == f"E {len(jobs)}" and len(rows) == len(jobs))
    attempts = {}
    stopped = False
    for i, (line, job) in enumerate(zip(rows, jobs, strict=True)):
        result = unpack(line, i, job, refs[job.key], tails[job.key])
        require(not stopped or result.status == "window")
        stopped = result.status == "window"
        attempts[job.key] = result
    require(len(attempts) == len(jobs))
    return attempts


def aggregate(jobs, attempts):
    by_class = {}
    work = {}
    for phase in ("multiple", "controls", "further"):
        keys = [j.key for j in jobs if j.stage == phase]
        results = [attempts[k] for k in keys]
        good = [r.count for r in results if r.count is not None]
        by_class[phase] = dict(assigned=len(results), outcomes=Counter(r.status for r in results),
                               over=sum(v > 100_000 for v in good), zero=good.count(0),
                               widths=Counter(v.bit_length() for v in good),
                               requests=sum(r.work["searches"] for r in results),
                               visits=sum(r.work["visits"] for r in results))
    for job in jobs:
        row = attempts[job.key]
        if row.status == "window":
            continue
        for p, (requests, hits) in zip(job.predicates, row.postings, strict=True):
            work.setdefault(p, Counter()).update(requests=requests, visits=hits, assignments=1)
    receipt = [[k, v.status, v.count, v.coefficients] for k, v in attempts.items()]
    return dict(groups=by_class, predicate_work=sorted(work.values(), key=lambda row: tuple(row[k] for k in
                ("visits", "requests", "assignments"))), answers=digest(encoded(receipt)))
