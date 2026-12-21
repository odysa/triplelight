"""Independent three-bag supplement. Keep it outside the scalar comparison."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace

from audit_pack import STORE, sha
from budget_report import finish, validate
from factor_compressed_receipts import ABORTS, read
from factor_diagnostic import encoded, inputs, write
from factor_hdt_capture import FREE, choose
from factor_hdt_isomorphism import MAX_BINDINGS, MAX_LABELS, compare
from factor_hdt_oracle import BYTE_LIMIT, ROW_LIMIT
from factor_hdt_verified import replies
from factor_panel import SCRATCH, Trial, release
from factor_scope import MANIFEST, digest, require
from run import ISOLATED_BNODES, TRIPLES, unique_object
from worker import PIPE_STATUSES, DeadlineExceeded, session

WORKER = "09689f67fdbb7281f0d06e391067beb90e9215e9"
LIMITS = dict(timeout=60, grace=2, startup_timeout=60, cache_mb=64, memory_mb=1024,
              max_rows=ROW_LIMIT, max_bytes=BYTE_LIMIT)
SECONDS = 150
REGISTRATION = "9b2974ef16b6b600c6210547e81e1eadcc5c4e491f13d9395164ae16ae88ef80"


def schedule(jobs, reference):
    require(len(jobs) == len(set(j.query for j in jobs)) == 3 and all(j.tier == "blank" for j in jobs))
    require(sha(reference))
    return dict(answers=reference, queries=digest(encoded([digest(j.query) for j in jobs])),
                assignments=3, hdt=REGISTRATION, checkout=MANIFEST, store=STORE, triples=TRIPLES,
                worker=WORKER, mode="ids", flags="off", fresh_process=True, rayon_threads=1,
                comparison=ISOLATED_BNODES, max_labels=MAX_LABELS, max_bindings=MAX_BINDINGS,
                limits=dict(LIMITS, free=FREE, scratch=SCRATCH, seconds_per_query=SECONDS))


def reference(selection, directory):
    require(digest((directory / "schedule.json").read_bytes()) == REGISTRATION)
    answers, _ = replies(directory, selection)
    signature, bags = [], []
    for i, item in enumerate(selection):
        if item.tier != "blank":
            continue
        row = answers[item.query]
        require(row["status"] == row["bag_status"] == row["bag"]["status"] == "ok")
        require(row["bag"]["blank_nodes"] > 0)
        signature.append((digest(item.query), row["bag"]["typed"]))
        bags.append((directory / "responses" / f"{i}.bag", row["count"]))
    require(len(bags) == 3)
    return digest(encoded(signature)), bags


def pressure(directory, stop, remaining):
    """Require space for the next response and room for all remaining timeouts."""
    if time.time() + SECONDS * remaining >= stop:
        return "window"
    if shutil.disk_usage(directory).free < FREE + SCRATCH + BYTE_LIMIT:
        return "space"
    return None


def attempt(binary, graph, count, folder, item, pool):
    folder.mkdir(mode=0o700)
    trace = folder / "trace"
    trace.touch(exist_ok=False)
    args = SimpleNamespace(**LIMITS, folder=folder, trace=trace, arm="off", store=graph, expected_triples=count)
    shutdown = "complete"
    with session("ids", binary, args, Trial) as worker:
        try:
            reply, body = worker.monitored(item.query, pool)
        except (DeadlineExceeded, TimeoutError, OSError, RuntimeError) as err:
            reply = dict(status="startup_timeout" if isinstance(err, (DeadlineExceeded, TimeoutError))
                         else "startup_failure", aborted=True)
            body = None
        if worker.proc is None or reply.get("aborted"):
            shutdown = "aborted"
        else:
            try:
                finish(worker)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                shutdown = "failed"
    if body is not None:
        with (folder / "answer").open("xb") as stream:
            stream.write(body)
    return dict(reply=reply, shutdown=shutdown, body=digest(body) if body is not None else None)


def capture(folder, jobs, frozen, graph, worker, stop):
    folder.mkdir(mode=0o700)
    write(folder / "schedule.json", frozen)
    tool = release(worker, "wdbench-ids", WORKER)
    blocked = pressure(folder, stop, len(jobs))
    source = None
    if blocked:
        for i, job in enumerate(jobs):
            write(folder / f"{i}.json", dict(query=digest(job.query), reply=dict(status=blocked)))
    else:
        with inputs("mirrors", graph) as (snapshot, source), ThreadPoolExecutor(max_workers=1) as pool:
            for i, item in enumerate(jobs):
                blocked = blocked or pressure(folder, stop, len(jobs) - i)
                if blocked:
                    packet = dict(reply=dict(status=blocked))
                else:
                    require(release(worker, "wdbench-ids", WORKER) == tool)
                    packet = attempt(worker / "wdbench-ids", snapshot, TRIPLES, folder / str(i), item, pool)
                write(folder / f"{i}.json", dict(query=digest(item.query), **packet))
                print(i + 1, packet["reply"]["status"], flush=True)
    require(release(worker, "wdbench-ids", WORKER) == tool)
    write(folder / "complete.json", dict(source=source, worker=tool))


def evaluate(packet, folder, columns, bag, expected):
    reply = packet["reply"]
    status = reply["status"]
    if status in ("window", "space"):
        require(not folder.exists() and set(packet) == {"query", "reply"})
        return dict(status=status)
    require(status in PIPE_STATUSES | ABORTS)
    log = folder / "budget-1"
    entries = log.read_bytes().splitlines() if log.is_file() else []
    require(packet["shutdown"] in ("complete", "failed", "aborted"))
    require((packet["shutdown"] == "aborted") == bool(reply.get("aborted")))
    if entries:
        line, = entries
        validate(json.loads(line, object_pairs_hook=unique_object), 1, LIMITS["memory_mb"])
    else:
        require(packet["shutdown"] != "complete")
    file = folder / "answer"
    require(file.exists() == (status == "ok") == (packet["body"] is not None))
    if status != "ok":
        return dict(status=status)
    body = file.read_bytes()
    require(digest(body) == packet["body"])
    if packet["shutdown"] != "complete":
        return dict(status="failed_shutdown")
    try:
        return compare(bag.read_bytes(), body, columns, expected, reply["id_rows"])
    except (TypeError, KeyError, ValueError, IndexError):
        return dict(status="invalid_answer")


def reduce(folder, jobs, references, frozen):
    require(read(folder / "schedule.json") == frozen)
    complete = read(folder / "complete.json")
    require(complete["worker"]["revision"] == WORKER and sha(complete["worker"]["sha256"]))
    if complete["source"] is not None:
        require(complete["source"] == dict(triples=TRIPLES, manifest=STORE))
    outcomes, checks, observed = Counter(), Counter(), Counter()
    identity = []
    for i, (item, (bag, expected)) in enumerate(zip(jobs, references, strict=True)):
        packet = read(folder / f"{i}.json")
        require(packet["query"] == digest(item.query))
        if complete["source"] is None:
            require(packet["reply"]["status"] in ("window", "space"))
        row = evaluate(packet, folder / str(i), item.variables, bag, expected)
        outcomes[row["status"]] += 1
        checks[row.get("permutation", "unavailable")] += 1
        if row["status"] == "match":
            observed.update(row["native"])
        identity.append((packet["query"], row.get("observed")))
    require(sum(outcomes.values()) == len(jobs))
    proof = digest(encoded(identity))
    if outcomes["match"] == len(jobs):
        require(proof == frozen["answers"])
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    return dict(schedule=digest(encoded(frozen)), **complete, receipts=digest(encoded(files)), outcomes=outcomes,
                permutation=checks, matched=observed, typed=proof)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("register", "capture", "reduce"))
    for name in ("queries", "receipts", "output"):
        parser.add_argument(name, type=Path)
    for name in ("private", "worker", "store", "hdt"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop", help="UTC cutoff as YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    selection = list(choose(args.queries, args.receipts))
    subset = [item for item in selection if item.tier == "blank"]
    if args.action == "capture":
        require(args.hdt is None)
        plan = read(args.output)
        require(plan == schedule(subset, plan["answers"]))
        stop = datetime.fromisoformat(args.stop).replace(tzinfo=timezone.utc).timestamp()
        capture(args.private, subset, plan, args.store, args.worker, stop)
    else:
        signature, bags = reference(selection, args.hdt)
        plan = schedule(subset, signature)
        if args.action == "register":
            write(args.output, plan)
        else:
            write(args.output, reduce(args.private, subset, bags, plan))
