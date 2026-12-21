"""Ordered read-only reference capture. Only SELECT text is sent to the independent evaluator."""

from collections import Counter
from dataclasses import dataclass
import shutil
import subprocess
import time

from factor_compressed_trials import SCOPE, requests
from factor_diagnostic import encoded, write
from factor_hdt_oracle import (HISTORY, LIMITS, ask, compile_worker, graph, interpreter, provenance,
                              sources, verdict)
from factor_scope import MANIFEST, digest, mirror, pinned, relevant, require
from worker import DeadlineExceeded

GUARD = 90
FREE = 15 << 30
HEADROOM = 96 << 20
PREVIOUS = "b532ec34fb944fe8141f526c3517a3237729bd7fc813aa2f2dd957c14ebe75fb"


@dataclass(frozen=True)
class Selection:
    query: bytes
    variables: tuple
    tier: str


def choose(checkout, receipts):
    pool = pinned(checkout)
    tiers = {item.query: item.tier for item in requests(checkout, receipts)}
    for case in sorted(relevant(pool), key=lambda c: c.rank):
        if tier := tiers.get(mirror(case.query)):
            yield Selection(case.query, tuple(sorted(case.variables)), tier)


def register(selection):
    require(digest(HISTORY.read_bytes()) == PREVIOUS)
    source, jars = provenance()
    tiers = Counter(item.tier for item in selection)
    require(tiers == dict(typed=26, blank=3, native=11, open=7))
    require(len({j.query for j in selection}) == len(selection))
    plan = [(digest(s.query), s.variables, s.tier) for s in selection]
    return dict(source=source, artifacts=digest(encoded(jars)), previous=PREVIOUS, java=sources(),
                tiers=tiers, scope=SCOPE, manifest=MANIFEST, schedule=digest(encoded(plan)),
                limits=dict(LIMITS, free=FREE, headroom=HEADROOM, stop_margin=GUARD))


def pressure(directory, stop):
    if time.time() >= stop - GUARD:
        return "window"
    if shutil.disk_usage(directory).free < FREE + HEADROOM:
        return "space"
    return None


def save(directory, i, item, packet):
    reply, scalar, bag = packet
    write(directory / f"{i}.json", dict(query=digest(item.query), reply=reply))
    for name, body in (("scalar", scalar), ("bag", bag)):
        if body is not None:
            with (directory / f"{i}.{name}").open("xb") as stream:
                stream.write(body)
    return verdict(reply, scalar, bag, set(item.variables))["status"]


def collect(worker, directory, selection, stop):
    blocked = None
    outcomes = Counter()
    for i, item in enumerate(selection):
        blocked = blocked or pressure(directory, stop)
        if blocked:
            packet = (dict(status=blocked), None, None)
        else:
            try:
                packet = ask(worker, item.query)
            except (DeadlineExceeded, OSError, ValueError, EOFError) as error:
                status = "client_timeout" if isinstance(error, DeadlineExceeded) else "transport_error"
                packet = (dict(status=status), None, None)
                worker.kill()
                worker.wait(timeout=5)
                blocked = "interrupted"
        outcome = save(directory, i, item, packet)
        outcomes[outcome] += 1
        print(i + 1, outcomes, flush=True)
    return outcomes


def metadata(path):
    item = path.stat()
    return item.st_dev, item.st_ino, item.st_mtime_ns, item.st_size


def capture(directory, selection, graph_file, index, tool, stop):
    directory.mkdir(mode=0o700)
    write(directory / "schedule.json", register(selection))
    cp = compile_worker(tool, directory)
    files = (graph_file, index / "receipt.json", index / "reverse.foq")
    before = [metadata(path) for path in files]
    dataset = graph(graph_file, index)
    require(pressure(directory, stop) is None)
    output = directory / "responses"
    output.mkdir()
    with interpreter(dataset, cp, directory) as process:
        outcomes = collect(process, output, selection, stop)
    require(before == [metadata(path) for path in files])
    compiled = {p.name: digest(p.read_bytes()) for p in sorted((directory / "classes").glob("*.class"))}
    version = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, timeout=10)
    write(directory / "complete.json", dict(outcomes=outcomes, classes=compiled,
                                             version=version.decode().splitlines()[0]))
