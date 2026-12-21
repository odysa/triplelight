"""One supervised child at a time for the predeclared synthetic count schedules."""

import argparse
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import platform
import re
import subprocess
from tempfile import TemporaryDirectory

from factor_fixtures import fixtures, graph
from factor_follow import additional as follow_cases, alternating
from factor_joined import additional as joined_cases
from factor_meter import Meter
from factor_panel import build, environment, release, typed, work
from factor_scope import digest, require
from factor_union import additional
from worker import DeadlineExceeded, deadline

SIZES = (1024, 16384)
ROUTES = ("direct", "exceptions", "auto", "race")
INTERSECTION = ("direct", "exceptions", "race", "intersect")
UNION = ("direct", "exceptions", "race", "union")
JOINED = ("direct", "exceptions", "race", "joined")
FOLLOW = ("direct", "exceptions", "joined", "follow")
REPETITIONS = 4
CACHE = ("hits", "misses", "reads", "bytes", "evictions")
REQUESTS = ("initial", "repeat")


def cases(size, routes):
    yield from fixtures(size)
    if routes in (UNION, JOINED, FOLLOW):
        yield from additional(size)
    if routes in (JOINED, FOLLOW):
        yield from joined_cases(size)
    if routes == FOLLOW:
        yield from follow_cases(size)


def source_graph(size, routes):
    yield from graph(size)
    if routes == FOLLOW:
        yield from alternating(size)


def schedule(size, routes=ROUTES):
    for rep in range(REPETITIONS):
        for j, item in enumerate(cases(size, routes)):
            shift = (rep + j) % len(routes)
            for route in routes[shift:] + routes[:shift]:
                first = (routes.index(route) + j + rep) % 2 == 0
                for traced in [first, not first]:
                    yield dict(size=size, rep=rep, case=item.name, route=route, traced=traced), item


def trace(raw, route):
    if route not in ("race", "intersect", "union", "joined", "follow"):
        return work(raw)
    lines = [s for s in raw.splitlines() if s.startswith(b"plan_trace strategy=optional-mass ")]
    if not lines:
        return None
    require(len(lines) == 1)
    row = lines[0]
    counts = {}
    if route == "follow":
        suffix = re.fullmatch(rb"(.+) credits=([0-9]+) point_reads=([0-9]+) point_hits=([0-9]+) outcome=accepted", row)
        require(suffix)
        counts.update(credits=int(suffix[2]), point_reads=int(suffix[3]), point_hits=int(suffix[4]))
        row = suffix[1] + b" outcome=accepted"
    if route in ("joined", "follow"):
        suffix = re.fullmatch(rb"(.+) joined=([0-9]+) live=([0-9]+) base_probes=([0-9]+) outcome=accepted", row)
        require(suffix)
        counts.update(joined=int(suffix[2]), live=int(suffix[3]), base_probes=int(suffix[4]))
        row = suffix[1] + b" outcome=accepted"
    if route in ("union", "joined", "follow"):
        header = re.fullmatch(rb"(.+) heads_bytes=([0-9]+) heads_refused=([0-9]+) (.+)", row)
        require(header)
        counts.update(heads_bytes=int(header[2]), heads_refused=int(header[3]))
        row = header[1] + b" " + header[4]
        suffix = re.fullmatch(rb"(.+) unions=([0-9]+) sources=([0-9]+) aliases=([0-9]+) outcome=accepted", row)
        require(suffix)
        counts.update(unions=int(suffix[2]), sources=int(suffix[3]), aliases=int(suffix[4]))
        row = suffix[1] + b" outcome=accepted"
    if route in ("intersect", "union", "joined", "follow"):
        suffix = re.fullmatch(rb"(.+) intersections=([0-9]+) meetings=([0-9]+) last_candidates=([0-9]+) outcome=accepted", row)
        require(suffix)
        counts.update(intersections=int(suffix[2]), meetings=int(suffix[3]), last_candidates=int(suffix[4]))
        row = suffix[1] + b" outcome=accepted"
    fields = re.fullmatch(rb"(.+) races=([0-9]+) abandoned=([0-9]+) outcome=accepted", row)
    require(fields)
    result = work(fields[1] + b" outcome=accepted")
    return dict(**result, races=int(fields[2]), abandoned=int(fields[3]), **counts)


def difference(before, after):
    values = tuple(b - a for a, b in zip(before, after, strict=True))
    require(all(n >= 0 for n in values))
    return dict(zip(("cpu_ns", "disk_bytes", "pageins"), values, strict=True))


def receive(child, meter, item=None):
    """The process interval includes IPC and serialization. Worker elapsed excludes both."""
    query = item.query() if item else b""
    before = meter.observe(child.pid)
    child.stdin.write(query + b"\n")
    child.stdin.flush()
    fields = child.stdout.readline(512).decode("ascii").split()
    if item is None:
        after = meter.observe(child.pid)
        require(fields == ["pong"])
        return difference(before, after)
    require(len(fields) == 13)
    state, elapsed, size, *counts = fields
    elapsed, size = int(elapsed), int(size)
    require(0 <= size <= 4096 and elapsed >= 0)
    body = child.stdout.read(size)
    after = meter.observe(child.pid)
    require(len(body) == size and (state == "ok") == (size > 0))
    result = dict(difference(before, after), status=state, elapsed_ns=elapsed,
                  index=dict(zip(CACHE, map(int, counts[:5]), strict=True)),
                  dictionary=dict(zip(CACHE, map(int, counts[5:]), strict=True)))
    if body:
        result["body"] = digest(body)
        if typed(body, item.count):
            result["typed"] = digest(json.dumps(json.loads(body), sort_keys=True).encode())
        else:
            result["status"] = "mismatch"
    return result


@contextmanager
def process(program, store, flags, stderr):
    with subprocess.Popen([program, store], env=flags, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=stderr) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.kill()


def policy(identity, _folder):
    flags = environment("off")
    flags["TL_OPTIONAL_MASS"] = identity["route"]
    if identity["traced"]:
        flags.update(TRIPLELIGHT_TRACE_PLAN="1", TRIPLELIGHT_TRACE_BLOCK_CACHE="1")
    return flags, lambda raw: trace(raw, identity["route"])


def trial(program, store, count, meter, identity, item, configure=policy):
    result = dict(**identity, query=digest(item.query()), count=item.count, attempts=[])
    with TemporaryDirectory() as tmp:
        flags, inspect = configure(identity, Path(tmp))
        flags["TRIPLELIGHT_SCRATCH_DIR"] = tmp
        log = Path(tmp) / "trace"
        try:
            with log.open("xb") as error, log.open("rb") as reader, process(program, store, flags, error) as child:
                with deadline(60):
                    require(child.stdout.readline(128) == f"ready {count}\n".encode())
                    result["ping"] = receive(child, meter)
                for name in REQUESTS:
                    with deadline(5):
                        row = receive(child, meter, item)
                        try:
                            row["plan"] = inspect(reader.read())
                        except ValueError:
                            row["plan"] = None
                            result["failure"] = "invalid_trace"
                        if row["status"] == "ok" and bool(row["plan"]) != identity["traced"]:
                            row["status"] = "trace_failure"
                        result["attempts"].append(dict(**row, phase=name))
                child.stdin.close()
                result["exit"] = child.wait(timeout=5)
        except (DeadlineExceeded, OSError, subprocess.TimeoutExpired, ValueError) as error:
            result["failure"] = type(error).__name__
    for name in REQUESTS[len(result["attempts"]):]:
        result["attempts"].append(dict(phase=name, status="incomplete"))
    return result


def collect(destination, loader, folder, revision, panels, configure):
    """Own the worker lifetime and archive for every physical schedule."""
    tool = release(folder, "factor_probe", revision)
    meter = Meter()
    host = dict(system=platform.system(), machine=platform.machine(), release=platform.release(),
                timebase=[meter.base.numer, meter.base.denom], worker=tool)
    with destination.open("xb") as out, gzip.GzipFile(fileobj=out, mode="wb", filename="", mtime=0) as sink:
        def save(row):
            sink.write(json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n")

        save(host)
        for size, graph, requests in panels:
            with build(loader, b"".join(graph)) as (store, info):
                save(dict(size=size, source=info))
                for identity, item in requests:
                    save(trial(folder / "factor_probe", store, info["triples"], meter, identity, item, configure))
            require(release(folder, "factor_probe", revision) == tool)
        save(dict(complete=True))


def capture(destination, loader, folder, revision, routes=ROUTES):
    panels = ((size, source_graph(size, routes), schedule(size, routes)) for size in SIZES)
    collect(destination, loader, folder, revision, panels, policy)


def controls(parser):
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--intersection", dest="routes", action="store_const", const=INTERSECTION)
    options.add_argument("--union", dest="routes", action="store_const", const=UNION)
    options.add_argument("--joined", dest="routes", action="store_const", const=JOINED)
    options.add_argument("--follow", dest="routes", action="store_const", const=FOLLOW)
    parser.set_defaults(routes=ROUTES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("destination", "loader", "worker"):
        parser.add_argument(field, type=Path)
    parser.add_argument("revision")
    controls(parser)
    args = parser.parse_args()
    capture(args.destination, args.loader, args.worker, args.revision, args.routes)
