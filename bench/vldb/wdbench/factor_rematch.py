"""Follow up the three unstarted bags and each complete group containing a timeout."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from audit_pack import STORE, sha
from factor_compressed_cases import POLICIES, WITH_DEFER
from factor_compressed_receipts import ABORTS, read, replay
from factor_compressed_trials import collect, order, requests, settings
from factor_compressed_verified import contract, panel
from factor_defer_verified import REVISION, assignment, repeat, same_producer, score
from factor_diagnostic import encoded, write
import factor_hdt_blank as blank
from factor_hdt_capture import choose
from factor_hdt_verified import replies
from factor_panel import LIMITS, SCRATCH, release
from factor_scope import digest, mirror, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES
from worker import PIPE_STATUSES

RESULTS = Path(__file__).resolve().parents[2] / "results"
FIRST = "b42a73c9ffc38bfc01396cd833545c1ec68f1d5ca10bec9d3d027790cd7c7190"
SKIPS = "66fca591c782cca090aaf9d5e31d46129a3e1e51c90c669b3809870713063634"
PRIMARY = "6381b482f2c4267e5e441d5538af812c4ea8723a70b5969e120f24e2e7efaf1d"
TIMEOUT = 10


def archive(folder):
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    return digest(encoded(files))


def scheduled(jobs):
    return order(jobs, WITH_DEFER)


def selection(jobs, old):
    """Select by timeout alone. Retain whole panels in the original job order."""
    require(len(set(jobs)) == len(jobs))
    return [job for job in jobs if any(old[job, mode]["status"] == "timeout" for mode in WITH_DEFER)]


def first_pass(folder, jobs):
    path = RESULTS / "optional-defer-verified/report.json"
    require(digest(path.read_bytes()) == FIRST)
    header = read(path)
    require(archive(folder) == header["archive"] and read(folder / "schedule.json") == assignment(jobs))
    old = {}
    for i, (_, mode, job) in enumerate(scheduled(jobs)):
        old[job, mode] = replay(folder / f"{i:03}", read(folder / f"{i:03}.json"), mode, job)
    require(digest(encoded(list(old.values()))) == header["receipts"] and len(old) == 752)
    return old


def blank_schedule(subset):
    root = RESULTS / "optional-hdt-blank"
    prior = read(root / "report.json")
    require(digest((root / "report.json").read_bytes()) == SKIPS and prior["outcomes"] == {"window": 3})
    raw = read(root / "schedule.json")
    require(raw == blank.schedule(subset, raw["answers"]) and digest(encoded(raw)) == prior["schedule"])
    return raw


def registration(selected, old, bags):
    lines = [(rotation, mode, digest(job.query), old[job, mode]["status"])
             for rotation, mode, job in scheduled(selected)]
    statuses = Counter(line[-1] for line in lines)
    require(len(selected) == 3 and len(lines) == 48 and statuses == dict(timeout=25, ok=23))
    require(all(job.tier == "native" for job in selected))
    return dict(first=FIRST, primary=PRIMARY, before=SKIPS, blank=digest(encoded(bags)), worker=REVISION,
                store=STORE, triples=TRIPLES, schedule=digest(encoded(lines)), attempts=len(lines),
                controls=list(WITH_DEFER), prior=statuses, fresh_process=True,
                limits=dict(LIMITS, timeout=TIMEOUT, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD))


def configure(mode, folder):
    flags, limits = settings(mode, folder)
    return flags, dict(limits, timeout=TIMEOUT)


def primary_closed(folder):
    require(digest((folder / "schedule.json").read_bytes()) == PRIMARY)
    plan = read(folder / "schedule.json")
    done = read(folder / "complete.json")
    require(done["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(done["worker"]["revision"] == plan["worker"] and sha(done["worker"]["sha256"]))
    require(plan["attempts"] == 454)
    observed, stopped, attempted = [], None, 0
    for i in range(plan["attempts"]):
        row = read(folder / f"{i:03}.json")
        observed.append((row["query"], row["mode"]))
        status = row["reply"]["status"]
        if status in ("space", "window"):
            require(stopped in (None, status) and not (folder / f"{i:03}").exists())
            stopped = status
        else:
            require(stopped is None and status in PIPE_STATUSES | ABORTS)
            require((folder / f"{i:03}/trace").is_file() and row["shutdown"] in ("complete", "failed", "aborted"))
            attempted += 1
    require(digest(encoded(observed)) == plan["schedule"] and len(set(observed)) == plan["attempts"])
    return dict(archive=archive(folder), attempted=attempted, blocked=stopped, worker=done["worker"])


def skipped(folder, plan, requests, worker, reason):
    """Record every unopened assignment without accessing the graph."""
    require(reason in ("space", "window"))
    folder.mkdir(mode=0o700)
    write(folder / "schedule.json", plan)
    for index, request in requests:
        write(folder / f"{index}.json", dict(request, reply=dict(status=reason)))
    write(folder / "complete.json", dict(source=None, worker=release(worker, "wdbench-ids", REVISION)))


def capture(folder, selected, plan, subset, bags, store, worker, stop, primary):
    previous = primary_closed(primary)
    folder.mkdir(mode=0o700)
    write(folder / "sequence.json", dict(primary=previous, plan=digest(encoded(plan))))
    if previous["blocked"]:
        records = ((i, dict(query=digest(job.query))) for i, job in enumerate(subset))
        skipped(folder / "blank", bags, records, worker, previous["blocked"])
    else:
        blank.capture(folder / "blank", subset, bags, store, worker, stop)
    target = folder / "timeout"
    reason = previous["blocked"] or pressure(folder, stop)
    if reason:
        records = ((f"{i:03}", dict(query=digest(item.query), mode=mode))
                   for i, (_, mode, item) in enumerate(scheduled(selected)))
        skipped(target, plan, records, worker, reason)
    else:
        collect(target, selected, plan, store, worker, stop, configure)


def checked(row, reference):
    if "number" in row and row.get("shutdown") != "complete":
        return "unclean_shutdown"
    return score(row, reference)


def outcome(old, current, references):
    result = Counter()
    for key, row in current.items():
        item, _ = key
        earlier = old[key]
        if earlier["status"] == "timeout":
            result["timeout_to_" + checked(row, references[item.query])] += 1
        else:
            result["ok_to_" + repeat(earlier, row)] += 1
    return result


def reduce(folder, selected, old, plan, selection, subset, bags, hdt, primary):
    sequence = read(folder / "sequence.json")
    require(sequence == dict(primary=primary_closed(primary), plan=digest(encoded(plan))))
    signature, answers = blank.reference(selection, hdt)
    require(bags == blank.schedule(subset, signature))
    original = blank.reduce(folder / "blank", subset, answers, bags)
    references = {mirror(q): value for q, value in replies(hdt, selection)[0].items()}
    target = folder / "timeout"
    done = read(target / "complete.json")
    require(done["source"] in (None, dict(triples=TRIPLES, manifest=STORE)))
    require(done["worker"] == original["worker"] and read(target / "schedule.json") == plan)
    current = {}
    for i, (_, mode, item) in enumerate(scheduled(selected)):
        packet = read(target / f"{i:03}.json")
        if done["source"] is None:
            require(packet["reply"]["status"] in ("space", "window"))
        current[item, mode] = replay(target / f"{i:03}", packet, mode, item)
    require(len(current) == plan["attempts"])
    if blocked := sequence["primary"]["blocked"]:
        require(original["outcomes"] == {blocked: len(subset)} and done["source"] is None)
        require(all(row["status"] == blocked for row in current.values()))
    independent = Counter(checked(row, references[item.query]) for (item, _), row in current.items())
    matched = {policy: same_producer(selected, current, policy) for policy in POLICIES}
    by_mode = {mode: panel([current[j, mode] for j in selected]) for mode in WITH_DEFER}
    complete = Counter(contract({m: current[item, m] for m in WITH_DEFER}) for item in selected)
    return dict(sequence=sequence, archive=archive(folder), blank=original, worker=done["worker"],
                attempts=plan["attempts"], original=plan["prior"], outcomes=outcome(old, current, references),
                independent=independent, agreement=complete, modes=by_mode, matched=matched,
                receipts=digest(encoded(list(current.values()))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("register", "capture", "reduce"))
    for name in ("checkout", "receipts", "earlier", "output"):
        parser.add_argument(name, type=Path)
    for name in ("primary", "worker", "store", "hdt", "private"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    all_jobs = list(requests(args.checkout, args.receipts))
    baseline = first_pass(args.earlier, all_jobs)
    cohort = selection(all_jobs, baseline)
    original = list(choose(args.checkout, args.receipts))
    controls = [item for item in original if item.tier == "blank"]
    fixed = blank_schedule(controls)
    frozen = registration(cohort, baseline, fixed)
    if args.action == "register":
        write(args.output, frozen)
    elif args.action == "capture":
        require(args.hdt is None and read(args.output) == frozen)
        end = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        capture(args.private, cohort, frozen, controls, fixed, args.store, args.worker, end, args.primary)
    else:
        write(args.output, reduce(args.private, cohort, baseline, frozen, original, controls, fixed,
                                  args.hdt, args.primary))
