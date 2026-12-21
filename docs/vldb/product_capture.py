"""Run fresh ID workers in two alternating blocks. Workers receive only query text."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

from .terminal_products import scope, jobs
from audit_pack import STORE
from factor_compressed_trials import collect, order
from factor_diagnostic import encoded, write
from factor_panel import LIMITS, SCRATCH, environment
from factor_scope import digest, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES

CONTROLS = ("off", "wide")
REVISION = "e4c95bd43b6c0de2da6ca5a83c5f4943bfd0f2f8"


def assignment(items):
    return ((item.query, mode) for _, mode, item in order(items, CONTROLS))


def register(items):
    plan = [(digest(q), mode) for q, mode in assignment(items)]
    require(len(plan) == len(set(plan)) == 454)
    return dict(scope=digest(encoded(scope(items))), worker=REVISION, triples=TRIPLES, store=STORE,
                schedule=digest(encoded(plan)), attempts=len(plan), controls=list(CONTROLS), fresh_process=True,
                limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD))


def settings(control, _folder):
    require(control in CONTROLS)
    flags = dict(environment("off"), TRIPLELIGHT_TRACE_PLAN="1")
    if control == "wide":
        flags["TL_FACTOR_PRODUCT"] = "wide"
    return flags, LIMITS


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("schedule", type=Path)
    for name in ("private", "worker", "store"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop", help="UTC close, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    cases = jobs(args.checkout)
    manifest = register(cases)
    if args.mode == "register":
        write(args.schedule, manifest)
    else:
        require(args.schedule.read_bytes() == encoded(manifest))
        cutoff = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        require(pressure(args.private.parent, cutoff) is None)
        collect(args.private, cases, manifest, args.store, args.worker, cutoff, settings)
