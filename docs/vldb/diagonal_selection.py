"""Register every repeated endpoint in the pinned multiple-pattern family before the native trial."""

import argparse
from pathlib import Path

from .output_limits import columns
from factor_compressed_trials import collect, order
from factor_diagnostic import encoded, write
from factor_panel import SCRATCH, environment
from factor_scope import MANIFEST, digest, parse, pinned, require
from factor_verified import GUARD, MIN_SPACE
from audit_pack import STORE
from run import TRIPLES

WORKER = "02309a293e3cb770042326ea66431a370a9707e8"
MODES = ("off", "minimal", "loop", "loop-guards")
LIMITS = dict(timeout=10, grace=2, startup_timeout=60, memory_mb=1024,
              cache_mb=64, max_rows=100000, max_bytes=32 << 20)


def diagonal(query):
    atoms, arms = parse(query)
    require(not arms)
    return any(s.startswith(b"?") and s == o and not p.startswith(b"?") for s, p, o in atoms)


def inputs(checkout):
    cases = pinned(checkout)
    projections = columns.frozen(cases)
    domain = [q for q in cases if q.category == "multiple_bgps"]
    matched = [q for q in domain if diagonal(q.query)]
    require(len(domain) == 681 and len(matched) == len({q.query for q in matched}) == 6)
    require(all(set(projections[q.key].required) == q.variables for q in matched))
    return matched


def settings(mode, _folder):
    require(mode in MODES)
    flags = dict(environment("off"), TRIPLELIGHT_TRACE_PLAN="1")
    if mode != "off":
        flags["TL_CRJ_DISJOINT"] = mode
    return flags, LIMITS


def register(cases):
    lines = [(r, mode, digest(job.query), sorted(job.variables)) for r, mode, job in order(cases, MODES)]
    require(len(lines) == 24)
    return dict(manifest=MANIFEST, store=STORE, worker=WORKER, triples=TRIPLES,
                domain=681, assigned=6, attempts=len(lines), schedule=digest(encoded(lines)),
                limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD),
                controls=list(MODES), fresh_process=True, threads=1)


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
        from datetime import datetime, timezone
        from factor_verified import pressure

        require(args.schedule.read_bytes() == encoded(plan))
        stop = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        require(pressure(args.private.parent, stop) is None)
        collect(args.private, cohort, plan, args.store, args.worker, stop, settings)
