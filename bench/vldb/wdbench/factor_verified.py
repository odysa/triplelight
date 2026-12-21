"""Freeze, capture and verify complete Jena lengths for OPTIONAL COUNT mirrors."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import time
from types import SimpleNamespace

from audit_pack import STORE, sha, uint
from budget_report import finish, validate
from factor_diagnostic import checked_rows, encoded, inputs, pairs, write
from factor_follow_panel import POINT
from factor_joined import joined
from factor_panel import LIMITS, MEMORY, SCRATCH, WORK, Trial, release, typed
from factor_race import JOINED, trace
from factor_race_report import EXTRA, JOINED_FIELDS, UNION_FIELDS, probes
from factor_scope import (MANIFEST, RECEIPTS, digest, mirror, observations_for, parse,
                          pinned, relevant, require)
from factor_union import profiles
from run import TRIPLES, unique_object
from worker import DeadlineExceeded, session

LENGTHS = "fbb698a6b6eaa30792e25b517d708a6743b99af1b128a0693acad65a9fe047e9"
REVISION = "9e751d7edd3b94842631a9883f112c8fd2cf88f4"
MODES = JOINED
GROUPS = ("typed", "blank")
SHAPES = ("single", "multiple", "joined")
EXTRA_FIELDS = {"direct": set(), "exceptions": set(), "race": {"races", "abandoned"},
                "joined": EXTRA | JOINED_FIELDS | UNION_FIELDS | {"races", "abandoned"}}
EXTRA_FIELDS["follow"] = EXTRA_FIELDS["joined"] | POINT
MIN_SPACE = 15 << 30
GUARD = 90


@dataclass(frozen=True)
class Job:
    query: bytes
    count: int
    source: str
    shape: str
    mandatory: int
    width: int


def assignment(root, receipts):
    pool = pinned(root)
    ids, jena, native = observations_for(pool, receipts)
    raw = (receipts / "derived-counts.json").read_bytes()
    require(digest(raw) == LENGTHS)
    counts = json.loads(raw, object_pairs_hook=unique_object)
    require(counts["pack_sha256"] == RECEIPTS["derived.json"])
    sequence = counts["modes"]["jena"]["series"]["row_counts"]
    lengths = dict(zip(jena, sequence, strict=True))
    for case in sorted(relevant(pool), key=lambda c: c.rank):
        query = case.query
        small = [(1, m, q) for m, q in profiles(query)]
        large = [(n, m, q) for n, m, q in joined(query) if m]
        answer = jena[case.key]
        count = lengths[case.key]
        if not (small or large) or count is None:
            continue
        require(ids[case.key] == answer and native[case.key] == count and uint(count))
        if isinstance(answer, list):
            require(answer[0] == count and sha(answer[1]))
            source = "typed"
        else:
            require(answer == "unsupported_bnode")
            source = "blank"
        (n, m, _), = small + large
        shape = "joined" if n > 1 else "single" if m == 1 else "multiple"
        left, arms = parse(query)
        require(len(left) >= n)
        yield Job(mirror(query), count, source, shape, n, n + sum(len(a) for a, _ in arms))


def schedule(jobs, modes=MODES):
    """Each rank stride gets one complete rotation of the controls."""
    for rotation in range(len(modes)):
        batch = jobs[rotation::len(modes)]
        for mode in modes[rotation:] + modes[:rotation]:
            yield rotation, mode, batch


def cohort(jobs):
    return dict(assigned=len(jobs), rows=sum(job.count for job in jobs),
                shapes=Counter(job.shape for job in jobs),
                mirrors=digest(b"".join(sorted(bytes.fromhex(digest(job.query)) for job in jobs))))


def registration(jobs, modes=MODES, revision=REVISION):
    plan = [(r, mode, digest(job.query), job.count) for r, mode, batch in schedule(jobs, modes) for job in batch]
    subsets = {g: cohort([j for j in jobs if j.source == g]) for g in GROUPS}
    require(len(plan) == 88 * len(modes) and [subsets[g]["assigned"] for g in GROUPS] == [77, 11])
    return dict(manifest=MANIFEST, references=dict(RECEIPTS, **{"derived-counts.json": LENGTHS}),
                store=STORE, triples=TRIPLES, worker=revision, schedule=digest(encoded(plan)),
                controls=list(modes), limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE),
                scheduled=len(plan), cohorts=subsets)


def pressure(folder, stop):
    if time.time() >= stop - GUARD:
        return "window"
    if shutil.disk_usage(folder).free < MIN_SPACE + SCRATCH:
        return "space"
    return None


def issue(worker, stream, job, pool, path):
    try:
        reply, body = worker.monitored(job.query, pool)
    except (OSError, DeadlineExceeded, TimeoutError, RuntimeError) as err:
        worker.stop("startup_failure")
        reply = dict(status="startup_timeout" if isinstance(err, (DeadlineExceeded, TimeoutError))
                     else "startup_failure", aborted=True)
        body = None
    if worker.proc is not None and reply.get("aborted"):
        worker.stop(reply["status"])
    worker.request += 1
    raw = stream.read()
    row = dict(query=digest(job.query), status=reply["status"], start=worker.starts,
               request=worker.request, aborted=reply.get("aborted", False))
    # Keep even mismatches and malformed plans privately before validation.
    write(path, dict(reply=reply, body=body.hex() if body is not None else None, trace=raw.hex()))
    try:
        row["plan"] = trace(raw, worker.args.arm)
    except ValueError:
        row.update(plan=None, invalid_trace=True)
    if reply["status"] == "ok":
        row["body"] = digest(body)
        if reply["id_rows"] == 1 and typed(body, job.count):
            row["typed"] = digest(json.dumps(json.loads(body), sort_keys=True).encode())
        else:
            row["status"] = "mismatch"
    return row


def execute(binary, store, folder, arm, jobs, stop, count=TRIPLES):
    folder.mkdir(mode=0o700)
    log = folder / "trace"
    log.touch(exist_ok=False)
    args = SimpleNamespace(**LIMITS, store=store, expected_triples=count, arm=arm, folder=folder, trace=log)
    rows = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        with session("ids", binary, args, Trial) as worker, log.open("rb") as stream:
            for i, job in enumerate(jobs):
                reason = pressure(folder, stop)
                if reason:
                    rows.extend(dict(query=digest(j.query), status=reason) for j in jobs[i:])
                    break
                rows.append(issue(worker, stream, job, pool, folder / f"{i}.json"))
            if worker.proc is not None:
                finish(worker)
    for start in range(1, worker.starts + 1):
        batch = [row for row in rows if row.get("start") == start]
        data = (folder / f"budget-{start}").read_bytes().splitlines()
        require(len(data) == len(batch) or (batch[-1]["aborted"] and len(data) == len(batch) - 1))
        for line, row in zip(data, batch):
            memory = json.loads(line, object_pairs_hook=unique_object)
            validate(memory, row["request"], LIMITS["memory_mb"])
            row["memory"] = {key: memory[key] for key in MEMORY}
    return rows


def capture(jobs, folder, store, worker, stop, frozen):
    folder.mkdir(mode=0o700)
    tool = release(worker, "wdbench-ids", frozen["worker"])
    write(folder / "schedule.json", frozen)
    with inputs("mirrors", store) as (graph, source):
        for rotation, mode, batch in schedule(jobs, frozen["controls"]):
            require(release(worker, "wdbench-ids", frozen["worker"]) == tool)
            label = f"{rotation}-{mode}"
            rows = execute(worker / "wdbench-ids", graph, folder / label, mode, batch, stop)
            write(folder / f"{label}.json", rows)
            print(label, Counter(t["status"] for t in rows), flush=True)
    require(release(worker, "wdbench-ids", frozen["worker"]) == tool)
    write(folder / "complete.json", dict(source=source, worker=tool))


def check(arm, batch, rows):
    canonical = []
    for job, row in zip(batch, rows, strict=True):
        require(row["query"] == digest(job.query))
        if row["status"] in ("space", "window"):
            require(set(row) == {"query", "status"})
            continue
        plan = row["plan"]
        if plan is not None:
            require(set(plan) == set(WORK) | EXTRA_FIELDS[arm])
            require(all(uint(x) for x in plan.values()))
            if arm in ("joined", "follow"):
                require(plan["heads_refused"] <= 1)
                if row["status"] == "ok":
                    require(plan["descriptor_bytes"] + plan["heads_bytes"] <= row["memory"]["peak_reserved_bytes"])
            # Both a successful seek and a positive point read can
            # supply a repeated degree. Restore ordered positioning
            # for this shared invariant only. Retain actual probes.
            if arm == "follow":
                require(plan["point_hits"] <= plan["point_reads"] <= plan["counts"])
                plan = dict(plan, seeks=plan["seeks"] + plan["point_hits"])
            plan = {key: plan[key] for key in WORK}
        checked = dict(row, plan=plan)
        if "invalid_trace" in checked:
            require(checked.pop("invalid_trace") is True and plan is None)
        canonical.append(checked)
    checked_rows(arm, [(None, j.query, j.count) for j in batch[:len(canonical)]], canonical)


def work_bound(job, plans):
    """One optional component and at most one independent mandatory factor."""
    d, e, race, w = (probes(plans[k]) for k in MODES)
    require(race <= 2 * min(d, e) + job.width + 1)
    candidate = plans["joined"]
    if not candidate["intersections"]:
        return "no_intersection"
    require(candidate["races"] == candidate["abandoned"] == 0)
    require(candidate["intersections"] == 1)
    if candidate["joined"]:
        n = job.mandatory
        q = candidate["sources"]
        m = q + candidate["aliases"]
        require(n >= 2 and m >= q >= 1 and job.shape == "joined")
        require(w <= e and (n + m) * w <= max(n + m, n + 2*q) * d)
        return "joined"
    if candidate["unions"]:
        q = candidate["sources"]
        m = q + candidate["aliases"]
        require(m >= 2 and job.shape == "multiple")
        require(2 * w <= 3 * e and (1 + m) * w <= max(1 + m, 1 + 2*q) * d)
        return "multiple"
    require(2 * w <= 3 * min(d, e))
    return "single"


def compare(jobs, rows, arm, target="joined"):
    counts = Counter()
    for job in jobs:
        other, candidate = rows[job, arm], rows[job, target]
        if any(r["status"] != "ok" or not r.get("plan") for r in (candidate, other)):
            counts["incomplete"] += 1
            continue
        a, b = probes(candidate["plan"]), probes(other["plan"])
        counts["fewer" if a < b else "more" if a > b else "equal"] += 1
        counts[f"{target}_probes"] += a
        counts["other_probes"] += b
    return counts


def arm_totals(jobs, rows, modes):
    result = cohort(jobs)
    matrix = {m: [rows[j, m] for j in jobs] for m in modes}
    result["modes"] = {}
    for mode, data in matrix.items():
        plans = [r["plan"] for r in data if r.get("plan")]
        memory = [r["memory"] for r in data if "memory" in r]
        result["modes"][mode] = dict(
            outcomes=Counter(r["status"] for r in data), traced=len(plans),
            invalid_trace=sum(bool(r.get("invalid_trace")) for r in data),
            work={k: sum(p[k] for p in plans) for k in set(WORK) | EXTRA_FIELDS[mode]},
            recorded=len(memory), peak=max((r["peak_reserved_bytes"] for r in memory), default=None),
            memory={k: sum(m[k] for m in memory) for k in MEMORY},
            **{f"transitions_to_{modes[-1]}": pairs(data, matrix[modes[-1]])})
    return result


def summarize(jobs, rows):
    result = arm_totals(jobs, rows, MODES)
    common = Counter()
    paired = Counter()
    totals = Counter()
    for job in jobs:
        data = {m: rows[job, m] for m in MODES}
        if any(r["status"] != "ok" or not r.get("plan") for r in data.values()):
            common["incomplete"] += 1
            continue
        plans = {m: r["plan"] for m, r in data.items()}
        route = work_bound(job, plans)
        common[route] += 1
        calls = {m: probes(p) for m, p in plans.items()}
        totals.update(calls)
        for name, comparator in [("race", calls["race"]), ("better", min(calls["direct"], calls["exceptions"]))]:
            sign = "fewer" if calls["joined"] < comparator else "more" if calls["joined"] > comparator else "equal"
            paired[f"{name}_{sign}"] += 1
    result.update(complete_work=totals, comparisons=paired, checked=common,
                  pairwise={m: compare(jobs, rows, m) for m in MODES[:-1]})
    return result


def replay(folder, arm, batch, rows):
    """Independently read the original request, plan and reservation records."""
    for i, (job, row) in enumerate(zip(batch, rows, strict=True)):
        path = folder / f"{i}.json"
        if row["status"] in ("window", "space"):
            require(not path.exists())
            continue
        raw = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
        reply = raw["reply"]
        require(reply.get("aborted", False) == row["aborted"])
        if raw["body"] is None:
            require(reply["status"] == row["status"] != "ok")
        else:
            body = bytes.fromhex(raw["body"])
            require(reply["status"] == "ok" and row["body"] == digest(body))
            correct = reply["id_rows"] == 1 and typed(body, job.count)
            require(row["status"] == ("ok" if correct else "mismatch"))
        try:
            parsed = trace(bytes.fromhex(raw["trace"]), arm)
        except ValueError:
            require(row.get("invalid_trace") is True)
        else:
            require(not row.get("invalid_trace") and parsed == row["plan"])
        if "memory" in row:
            log = folder / ("budget-" + str(row["start"]))
            line = log.read_bytes().splitlines()[row["request"] - 1]
            memory = json.loads(line, object_pairs_hook=unique_object)
            validate(memory, row["request"], LIMITS["memory_mb"])
            require({key: memory[key] for key in MEMORY} == row["memory"])


def reduce(jobs, folder, frozen=None, report=summarize):
    def read(name):
        return json.loads((folder / name).read_bytes(), object_pairs_hook=unique_object)
    if frozen is None:
        frozen = registration(jobs)
    require(read("schedule.json") == frozen)
    meta = read("complete.json")
    require(meta["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(meta["worker"]["revision"] == frozen["worker"] and sha(meta["worker"]["sha256"]))
    records, ledger = {}, []
    for rotation, mode, batch in schedule(jobs, frozen["controls"]):
        rows = read(f"{rotation}-{mode}.json")
        check(mode, batch, rows)
        replay(folder / f"{rotation}-{mode}", mode, batch, rows)
        ledger.extend(rows)
        for job, row in zip(batch, rows, strict=True):
            require((job, mode) not in records)
            records[job, mode] = row
    require(len(records) == len(ledger) == frozen["scheduled"])
    groups = {}
    for group in GROUPS:
        cohort_jobs = [j for j in jobs if j.source == group]
        groups[group] = dict(all=report(cohort_jobs, records), **{
            k: report([j for j in cohort_jobs if j.shape == k], records) for k in SHAPES})
    # The raw ledgers include diagnostic timings and potentially bad
    # scalar answers. Publish one checksum for the entire private set.
    source = [digest(p.read_bytes()) for p in sorted(folder.rglob("*")) if p.is_file()]
    return dict(frozen=frozen, receipts=digest(encoded(ledger)), archive=digest(encoded(source)),
                worker=meta["worker"], groups=groups)


def main(modes=MODES, revision=REVISION, report=summarize, description=__doc__):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("mode", choices=("register", "capture", "reduce"))
    for name in ("queries", "receipts", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--stop", help="end of the allocated read-only window in UTC, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    jobs = list(assignment(args.queries, args.receipts))
    frozen = registration(jobs, modes, revision)
    if args.mode == "register":
        write(args.output, frozen)
    elif args.mode == "reduce":
        write(args.output, reduce(jobs, args.private, frozen, report))
    else:
        stop = datetime.fromisoformat(args.stop).replace(tzinfo=timezone.utc).timestamp()
        require(args.output.read_bytes() == encoded(frozen))
        require(pressure(args.private.parent, stop) is None)
        capture(jobs, args.private, args.store, args.worker, stop, frozen)


if __name__ == "__main__":
    main()
