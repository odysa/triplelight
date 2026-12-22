"""Check typed empty SELECTs and retain every outcome of the diagonal-support experiment."""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from . import diagonal_selection as trial
from .output_limits import report
from audit_pack import sha, uint
from budget_report import validate
from factor_compressed_receipts import ABORTS, observed, read
from factor_compressed_verified import distribution
from factor_diagnostic import encoded, write
from factor_scope import digest, require
from run import unique_object
from run_queries import canonical
from worker import PIPE_STATUSES


@dataclass(frozen=True)
class Reference:
    stage: str
    rows: int
    empty: str | None


def empty_signature(names):
    body = dict(head=dict(vars=sorted(names)), results=dict(bindings=[]))
    return canonical(encoded(body), False)


def verify(job, bags, lengths):
    raw = lengths.get(job.key)
    if job.key in bags:
        _, answer = bags[job.key]
        require(raw is None or raw == answer[0])
        require(answer == empty_signature(job.variables))
        return Reference("historical", 0, answer[1])
    require(uint(raw))
    if raw == 0:
        return Reference("derived_empty", 0, empty_signature(job.variables)[1])
    require(raw > trial.LIMITS["max_rows"])
    return Reference("oversized", raw, None)


def references(checkout, jobs):
    from .output_limits import subject_union
    _, bags, _, _, identity = report.inputs(checkout)
    lengths = subject_union.register()
    entries = {job.key: verify(job, bags, lengths) for job in jobs}
    observed = Counter(item.stage for item in entries.values())
    require(observed == dict(historical=3, derived_empty=1, oversized=2))
    order = [(digest(j.query), r.stage, r.rows, r.empty) for j in jobs for r in [entries[j.key]]]
    return entries, dict(typed=identity, subject=subject_union.RECEIPT, answers=digest(encoded(order)), stages=observed)


def compare(job, packet, reference):
    reply = packet["reply"]
    status = reply["status"]
    if status not in ("ok", "oversized_rows", "oversized_bytes"):
        return "unavailable"
    if not uint(reply.get("id_rows")) or reply["id_rows"] != reference.rows:
        return "different_rows"
    if status != "ok":
        return "count_only" if reference.stage == "oversized" and status == "oversized_rows" else "unexpected_cutoff"
    if reference.rows:
        return "unexpected_delivery"
    try:
        raw = bytes.fromhex(packet["body"])
        data = json.loads(raw, object_pairs_hook=unique_object)
        names = data["head"]["vars"]
        if (isinstance(names, list) and sorted(names) == sorted(job.variables)
                and data["results"]["bindings"] == [] and canonical(raw, False) == [0, reference.empty]):
            return "typed_empty"
    except (KeyError, ValueError, TypeError, IndexError):
        pass
    return "different_bag"


FIELDS = ("counts", "rows", "loaded", "examined", "hits", "skipped", "seeks", "bytes")
OUTCOMES = ("Exhausted", "NoSuccessor", "Candidate", "RowLimit", "SeekLimit", "Budget")


def trace(path, mode):
    lines = [line for line in path.read_bytes().splitlines() if line.startswith(b"plan_trace strategy=")]
    matches = [line for line in lines if b" loop_outcome=" in line]
    if not matches:
        require(not any(b"strategy=disjoint-loop" in line for line in lines))
        return "unreported" if mode.startswith("loop") else "off", {}
    require(len(matches) == 1 and mode in ("loop", "loop-guards"))
    line = matches[0].decode()
    tokens = line.split(" | ", 1)[0].split()
    entries = [entry.split("=", 1) for entry in tokens if entry.startswith("loop_")]
    require(len(entries) == 1 + len(FIELDS) and all(len(e) == 2 for e in entries))
    fields = dict(entries)
    require(set(fields) == {"loop_" + key for key in (*FIELDS, "outcome")})
    outcome = fields.pop("loop_outcome")
    require(outcome in OUTCOMES and all(v.isdecimal() for v in fields.values()))
    values = {k.removeprefix("loop_"): int(v) for k, v in fields.items()}
    require(1 <= values["counts"] <= 16 and values["seeks"] <= 4096)
    require(values["skipped"] <= values["hits"] <= values["examined"] <= values["loaded"] <= values["rows"])
    require((values["rows"] > 1 << 24) == (outcome == "RowLimit"))
    require(mode != "loop" or values["seeks"] == values["skipped"] == 0)
    proof = outcome in ("Exhausted", "NoSuccessor")
    require((tokens[1] == "strategy=disjoint-" + mode) == proof)
    if proof:
        require("out=0" in tokens)
    if outcome == "Exhausted":
        require(values["rows"] == values["examined"])
    if outcome == "NoSuccessor":
        require(values["seeks"] > 0)
    if outcome == "SeekLimit":
        require(values["seeks"] == 4096)
    return outcome, values


def observed_attempt(folder, packet, item, mode, inspect=trace):
    reply = packet["reply"]
    require(packet["query"] == digest(item.query) and packet["mode"] == mode)
    status = reply["status"]
    if status in ("window", "space"):
        require(not folder.exists() and set(packet) == {"reply", "query", "mode"})
        return dict(status=status, shutdown="unstarted", route="unstarted")
    require(status in PIPE_STATUSES | ABORTS)
    shutdown = packet["shutdown"]
    require(shutdown in ("complete", "aborted", "failed"))
    require((shutdown == "aborted") == bool(reply.get("aborted")))
    require((packet["body"] is not None) == (status == "ok"))
    log = folder / "budget-1"
    lines = log.read_bytes().splitlines() if log.is_file() else []
    memory = None
    if lines:
        line, = lines
        memory = json.loads(line, object_pairs_hook=unique_object)
        validate(memory, 1, trial.LIMITS["memory_mb"])
    else:
        require(shutdown != "complete")
    route, work = inspect(folder / "trace", mode)
    if "bytes" in work and memory:
        require(work["bytes"] <= memory["peak_reserved_bytes"])
    return dict(status=status, shutdown=shutdown, route=route,
                logical=work, memory=memory, samples=observed(packet["samples"]))


def score(folder, packet, item, mode, reference):
    row = observed_attempt(folder, packet, item, mode)
    agree = compare(item, packet, reference)
    if row["shutdown"] != "complete" and agree in ("typed_empty", "count_only"):
        agree = "shutdown_failure"
    return dict(row, agreement=agree)


def panel(rows):
    reports = [r["memory"] for r in rows if r.get("memory")]
    samples = [r["samples"] for r in rows if r.get("samples")]
    costs = Counter()
    for r in rows:
        costs.update(r.get("logical", {}))
    return dict(assigned=len(rows), totals=costs,
                outcomes={k: Counter(r[k] for r in rows) for k in ("status", "agreement", "shutdown", "route")},
                ledger={k: distribution(r[k] for r in reports)
                        for k in ("peak_reserved_bytes", "refusals", "spill_bytes", "flat_rows", "materialized_rows")},
                samples=sum(r["readings"] for r in samples), missing_samples=sum(r["unavailable"] for r in samples),
                process={k: distribution(r[k] for r in samples if k in r) for k in ("rss", "footprint")})


def summarize(checkout, folder):
    jobs = trial.inputs(checkout)
    frozen = trial.register(jobs)
    require(frozen == read(folder / "schedule.json"))
    meta = read(folder / "complete.json")
    require(meta["worker"]["revision"] == trial.WORKER and sha(meta["worker"]["sha256"]))
    require(meta["source"] == dict(triples=trial.TRIPLES, manifest=trial.STORE))
    answers, witness = references(checkout, jobs)
    records = {}
    for i, (_, mode, item) in enumerate(trial.order(jobs, trial.MODES)):
        reply = read(folder / f"{i:03}.json")
        records[mode, item.key] = score(folder / f"{i:03}", reply, item, mode, answers[item.key])
    require(len(records) == frozen["attempts"])

    def group(keys):
        modes = {mode: [records[mode, key] for key in keys] for mode in trial.MODES}
        paired = {mode: Counter(f'{a["status"]} to {b["status"]}' for a, b in zip(modes["off"], values, strict=True))
                  for mode, values in modes.items() if mode != "off"}
        return dict(assigned=len(keys), transitions=paired, modes={tag: panel(rows) for tag, rows in modes.items()})

    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    by_stage = {stage: group([k for k, ref in answers.items() if ref.stage == stage]) for stage in witness["stages"]}
    return dict(schedule=digest(encoded(frozen)), worker=meta["worker"], reference=witness,
                archive=digest(encoded(files)), checked=digest(encoded(list(records.values()))),
                all=group(list(answers)), stages=by_stage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.private))
