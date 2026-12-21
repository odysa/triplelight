"""Cold OPTIONAL readers at two cache limits and a separate split-reservation panel."""

from collections import Counter
from dataclasses import dataclass, asdict

from audit_pack import STORE
from factor_compressed_trials import SCOPE, collect, order, settings
from factor_diagnostic import encoded, write
from factor_panel import LIMITS, SCRATCH, release
from factor_scope import digest, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES

ROUTE = "joined/packed"


@dataclass(frozen=True)
class Reader:
    cache: int
    policy: str
    split: bool = False

    def switches(self):
        flags = {}
        if self.policy == "hybrid":
            flags.update(TL_PACKED_FILTER="hybrid", TL_PACKED_MULTI="adaptive")
        elif self.policy == "fence":
            flags.update(TL_PACKED_TAIL="stream", TL_PACKED_FILTER="fence", TL_PACKED_MULTI="window")
        else:
            require(self.policy == "full")
        if self.split:
            require(self.cache == 64 and self.policy != "full")
            flags.update(TL_PACKED_BORROW="split")
        return flags


PRIMARY = {f"{policy}{cache}": Reader(cache, policy) for cache in (64, 256)
           for policy in ("full", "hybrid", "fence")}
SPLIT = {f"{policy}64_split": Reader(64, policy, True) for policy in ("hybrid", "fence")}
READERS = {**PRIMARY, **SPLIT}


def configure(mode, folder):
    flags, limits = settings(ROUTE, folder)
    reader = READERS[mode]
    flags.update(reader.switches())
    return flags, dict(limits, cache_mb=reader.cache)


def registration(jobs, split, revision):
    modes = SPLIT if split else PRIMARY
    tiers = Counter(item.tier for item in jobs)
    require(tiers == dict(typed=26, blank=3, native=11, open=7))
    require(len({j.query for j in jobs}) == len(jobs))
    lines = [(r, m, digest(j.query), j.tier, j.expected, j.width) for r, m, j in order(jobs, tuple(modes))]
    require(len(lines) == (94 if split else 282))
    limits = {k: n for k, n in LIMITS.items() if k != "cache_mb"}
    controls = {name: dict(asdict(item), switches=item.switches()) for name, item in modes.items()}
    return dict(scope=SCOPE, worker=revision, route=ROUTE, store=STORE, triples=TRIPLES,
                schedule=digest(encoded(lines)), attempts=len(lines), controls=list(modes),
                parameters=controls, tiers=tiers, fresh_process=True,
                limits=dict(limits, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD))


def capture(folder, jobs, frozen, store, worker, stop):
    """Keep every assignment if the primary leaves no safe window for the supplement."""
    reason = pressure(folder.parent, stop)
    if not reason:
        collect(folder, jobs, frozen, store, worker, stop, configure)
        return
    tool = release(worker, "wdbench-ids", frozen["worker"])
    folder.mkdir(mode=0o700)
    write(folder / "schedule.json", frozen)
    for i, (_, mode, job) in enumerate(order(jobs, tuple(frozen["controls"]))):
        write(folder / f"{i:03}.json", dict(query=digest(job.query), mode=mode, reply=dict(status=reason)))
    write(folder / "complete.json", dict(source=None, stopped_before_open=reason, worker=tool))
