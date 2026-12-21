"""Fresh processes for ordered OPTIONAL sources. Raw responses stay private."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import subprocess
from types import SimpleNamespace

from audit_pack import STORE, uint
from budget_report import finish
from factor_compressed import configure
from factor_compressed_cases import ARMS, WITH_DEFER
from factor_compressed_scope import census, components
from factor_diagnostic import encoded, inputs, write
from factor_meter import Meter
from factor_joined import joined
from factor_union import profiles
from factor_panel import LIMITS, SCRATCH, Trial, release
from factor_scope import digest, mirror, observations_for, pinned, relevant, require
from factor_verified import GUARD, MIN_SPACE, assignment, pressure, schedule
from run import TRIPLES
from worker import DeadlineExceeded, session

REVISION = "ea1d7b4c148fb5efa72aaa32727e91e43ee525c2"
SCOPE = "061f6f7ab6d5f077c58a4f583fb987c6e82ee8db0bd7b9bbe8c468ba2032dd62"
MODES = ("direct/scalar", *ARMS)
TIERS = ("typed", "blank", "native", "open")


@dataclass(frozen=True)
class Request:
    query: bytes
    tier: str
    expected: int | None
    width: int


def requests(root, receipts):
    require(digest(encoded(census(root, receipts))) == SCOPE)
    pool = pinned(root)
    ids, _, native = observations_for(pool, receipts)
    known = {job.query: job for job in assignment(root, receipts)}
    for case in sorted(relevant(pool), key=lambda case: case.rank):
        found = list(components(case.query))
        if not found:
            continue
        (width, _, _, _), = found
        # All other independent mandatory factors must stay outside
        # the one OPTIONAL source measured by the cross-source check.
        require(not list(profiles(case.query)))
        require([n for n, m, _ in joined(case.query) if m] == [width])
        query = mirror(case.query)
        count = native[case.key]
        if query in known:
            tier = known[query].source
            require(known[query].count == count and tier in ("typed", "blank"))
        elif count is not None:
            require(uint(count) and ids[case.key] == "oversized_rows")
            tier = "native"
        else:
            require(ids[case.key] == "memory_limit")
            tier = "open"
        yield Request(query, tier, count, width)


def order(jobs, modes=MODES):
    return ((rotation, mode, job) for rotation, mode, batch in schedule(jobs, modes) for job in batch)


def register(jobs, modes=MODES, revision=REVISION):
    require(modes in (MODES, WITH_DEFER))
    tiers = Counter(item.tier for item in jobs)
    require(tiers == dict(typed=26, blank=3, native=11, open=7))
    require(len({j.query for j in jobs}) == len(jobs))
    plan = [(r, m, digest(j.query), j.tier, j.expected, j.width) for r, m, j in order(jobs, modes)]
    require(len(plan) == 47 * len(modes))
    return dict(scope=SCOPE, worker=revision, store=STORE, triples=TRIPLES, schedule=digest(encoded(plan)),
                attempts=len(plan), controls=list(modes), tiers=tiers, fresh_process=True,
                limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD))


class ObservedTrial(Trial):
    def controls(self):
        return dict(self.args.flags, TL_MEMORY_LOG=str(self.log))


class Resident:
    """Sample only this supervisor's live child before, during and after its request."""
    def __init__(self, meter):
        self.meter = meter
        self.samples = []

    def __call__(self, proc):
        if proc is None or proc.poll() is not None:
            self.samples.append(None)
            return
        try:
            measurement = self.meter.resident(proc.pid)
        except OSError:
            measurement = None
        self.samples.append(measurement if proc.poll() is None else None)


def settings(mode, folder):
    flags, _ = configure(dict(route=mode, traced=True), folder)
    return flags, LIMITS


def attempt(binary, graph, folder, mode, job, meter, pool, count=TRIPLES, configure_worker=settings):
    folder.mkdir(mode=0o700)
    trace = folder / "trace"
    trace.touch(exist_ok=False)
    flags, limits = configure_worker(mode, folder)
    args = SimpleNamespace(**limits, folder=folder, trace=trace, flags=flags, arm=mode,
                           store=graph, expected_triples=count)
    sample = Resident(meter)
    shutdown = "complete"
    with session("ids", binary, args, ObservedTrial) as worker:
        try:
            reply, body = worker.monitored(job.query, pool, sample)
        except (DeadlineExceeded, TimeoutError, OSError, RuntimeError) as err:
            reply = dict(status="startup_timeout" if isinstance(err, (DeadlineExceeded, TimeoutError))
                         else "startup_failure", aborted=True)
            body = None
        if worker.proc is not None and not reply.get("aborted"):
            try:
                finish(worker)
            except (ValueError, OSError, subprocess.TimeoutExpired):
                shutdown = "failed"
        else:
            shutdown = "aborted"
    return dict(query=digest(job.query), mode=mode, reply=reply, body=body.hex() if body is not None else None,
                shutdown=shutdown, samples=sample.samples)


def capture(folder, jobs, frozen, store, worker, stop, modes=MODES, revision=REVISION):
    require(frozen == register(jobs, modes, revision))
    collect(folder, jobs, frozen, store, worker, stop, settings)


def collect(folder, jobs, frozen, store, worker, stop, configure_worker):
    """One new process for each member of the supplied, validated schedule."""
    modes, revision = tuple(frozen["controls"]), frozen["worker"]
    require(len(jobs) * len(modes) == frozen["attempts"])
    folder.mkdir(mode=0o700)
    tool = release(worker, "wdbench-ids", revision)
    write(folder / "schedule.json", frozen)
    meter = Meter()
    stopped = None
    statuses = Counter()
    with inputs("mirrors", store) as (graph, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (rotation, mode, job) in enumerate(order(jobs, modes)):
            location = folder / f"{i:03}"
            stopped = stopped or pressure(folder, stop)
            if stopped:
                packet = dict(query=digest(job.query), mode=mode, reply=dict(status=stopped))
            else:
                require(release(worker, "wdbench-ids", revision) == tool)
                packet = attempt(worker / "wdbench-ids", graph, location, mode, job, meter, pool,
                                 configure_worker=configure_worker)
            write(location.with_suffix(".json"), packet)
            statuses[packet["reply"]["status"]] += 1
            if (i + 1) % len(modes) == 0:
                print(i + 1, rotation, statuses, flush=True)
    require(release(worker, "wdbench-ids", revision) == tool)
    write(folder / "complete.json", dict(source=source, worker=tool))
