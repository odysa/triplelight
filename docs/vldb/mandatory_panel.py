"""Register complete original SELECTs for the mandatory emptiness experiment."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import rescore
from .output_limits import columns, output_extension, report, subject_union
from audit_pack import STORE
from factor_compressed_receipts import read
from factor_compressed_trials import collect, order
from factor_diagnostic import encoded, write
from factor_panel import SCRATCH, environment
from factor_scope import MANIFEST, digest, parse, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES

WORKER = "f83f9305fa48ba67a707c5ad04e82cb87aca7475"
CONTROLS = {"primary": ("off", "mandatory"), "supplement": ("minimal",)}
LIMITS = dict(timeout=3, grace=2, startup_timeout=60, memory_mb=1024,
              cache_mb=64, max_rows=100000, max_bytes=32 << 20)
RESIDUAL = "c3759b1057878b528c4c7be6074202789a9ac80613d0b81413739874a99a27f3"
SEPARATOR = "bb46e084c194a9fa4b6a657d28db3e3be527082043f86272df9bdc9bb3a56f89"


@dataclass(frozen=True)
class Job:
    key: str
    query: bytes
    variables: set
    required: tuple
    cohort: str
    shape: str
    expected: list | None
    lower: int


def shape(query):
    """Eligibility by syntax alone, before term lookup and physical planning."""
    left, _ = parse(query)
    if not 2 <= len(left) <= 16 or any(p.startswith(b"?") or s == o for s, p, o in left):
        return None
    occurrences = Counter(v for s, _, o in left for v in (s, o) if v.startswith(b"?"))
    shared = {v for v, n in occurrences.items() if n > 1}
    if len(shared) == 1:
        return "one"
    if len(shared) == 2:
        return "linked" if any(s in shared and o in shared for s, _, o in left) else "two"
    return None


def select(cases, bags, earlier, labels, probes):
    meeting = [records for name, records in earlier if name.endswith("-meeting")]
    require(len(earlier) == 4 and len(meeting) == 2)
    refused = {q.key for q in cases if all(m[q.key] == "memory_limit" for m in meeting)}
    require(len(refused) == 752)
    require(Counter(labels[k] for k in refused) == dict(
        prior=344, independent_update=211, unresolved=154, refusal=34, within_rows=8, blank=1))
    layout = columns.frozen(cases)
    for case in cases:
        if case.category not in ("multiple_bgps", "opts"):
            continue
        axes = shape(case.query)
        if axes is None:
            continue
        key = case.key
        typed = bags[key][1] if key in bags else None
        lower = probes[key].lower if key in probes else 0
        if key in refused and labels[key] == "unresolved":
            require(typed is None)
            cohort = "positive_floor" if lower else "open"
        elif key in refused and labels[key] == "within_rows":
            require(typed is not None and typed[0] == 0)
            cohort = "known_empty"
        elif typed is not None and all(isinstance(m[key], list) for _, m in earlier):
            require(all(m[key] == typed for _, m in earlier))
            cohort = "positive_control" if typed[0] else "empty_control"
        else:
            continue
        require(typed is None or lower <= typed[0])
        yield Job(key, case.query, case.variables, layout[key].required, cohort, axes, typed, lower)


def inputs(checkout):
    cases, bags, *_ = report.inputs(checkout)
    sources, _ = subject_union.promote(checkout)
    _, labels = output_extension.known(sources)
    require([c.key for c in cases] == sources.keys)
    return list(select(cases, bags, list(rescore.logs()), labels, sources.probes))


def settings(mode, _folder):
    require(any(mode in modes for modes in CONTROLS.values()))
    flags = dict(environment("off"), TRIPLELIGHT_TRACE_PLAN="1")
    if mode != "off":
        flags["TL_CRJ_DISJOINT"] = mode
    return flags, LIMITS


def register(jobs):
    require(len(jobs) == len({q.query for q in jobs}) == len({q.key for q in jobs}) == 268)
    cohorts = Counter(q.cohort for q in jobs)
    require(cohorts == dict(positive_control=162, empty_control=24, known_empty=1, positive_floor=33, open=48))
    missing = [q.key for q in jobs if q.expected is None]
    require(len(missing) == 81 and digest(encoded(missing)) == RESIDUAL)
    entries = [(j.key, digest(j.query), sorted(j.variables), j.required, j.cohort, j.shape, j.expected, j.lower)
               for j in jobs]
    shape_counts = Counter((j.cohort, j.key.split("/")[0], j.shape) for j in jobs)
    common = dict(worker=WORKER, store=STORE, manifest=MANIFEST, triples=TRIPLES,
                  limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD),
                  threads=1, fresh_process=True, domain=2658, refused_both=752, assigned=len(jobs),
                  cohorts=cohorts, shapes=sorted([*k, n] for k, n in shape_counts.items()),
                  subject=subject_union.RECEIPT, assignments=digest(encoded(entries)),
                  residual=RESIDUAL, independent_plan=SEPARATOR)
    plans = {}
    for group, modes in CONTROLS.items():
        schedule = [(r, m, digest(j.query)) for r, m, j in order(jobs, modes)]
        require(len(schedule) == len(jobs) * len(modes))
        plans[group] = dict(common, controls=list(modes), attempts=len(schedule), schedule=digest(encoded(schedule)))
    return plans


def capture(folder, jobs, frozen, store, worker, stop):
    require(frozen == register(jobs) and pressure(folder.parent, stop) is None)
    folder.mkdir(mode=0o700)
    collect(folder / "primary", jobs, frozen["primary"], store, worker, stop, settings)
    statuses = Counter(read(folder / "primary" / f"{i:03}.json")["reply"]["status"]
                       for i in range(frozen["primary"]["attempts"]))
    block = "incomplete" if {"window", "space"} & statuses.keys() else pressure(folder, stop)
    write(folder / "policy.json", dict(primary=statuses, supplement_blocked=block))
    if block is None:
        collect(folder / "supplement", jobs, frozen["supplement"], store, worker, stop, settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("schedule", type=Path)
    for name in ("store", "private", "worker"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    cohort = inputs(args.checkout)
    plan = register(cohort)
    if args.mode == "register":
        write(args.schedule, plan)
    else:
        require(args.schedule.read_bytes() == encoded(plan))
        cutoff = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        capture(args.private, cohort, plan, args.store, args.worker, cutoff.timestamp())
