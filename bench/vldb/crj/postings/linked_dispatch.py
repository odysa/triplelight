"""Reconcile linked replay, ordered answers, CRJ counters and query-local reservations."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
import time

from ...wdbench.budget_report import finish, records, validate
from ...wdbench.prepare import digest
from ..prefixes.capture import LARGE, MANIFEST, cohort, reference
from . import slot_dispatch, slot_pressure
from .dispatch import PROBES, SHAPE
from .relay_dispatch import read_ledger
from .report import RESULTS, lines

DIRECTORY = RESULTS / "links"
REVISION = "03eb24207922006b5b59646ad3a94867e865f25f"
REPEAT = "c2rpqs/234"
PREFIX = "c2rpqs/125"
PREFIX_SHA256 = "637fa0cd43142dbe5684da12550bdcfe7558ce6448684a5bd2d8e662685687f6"
PANEL = ("slot4", "slotbits4", "linked4", "minority4", "linked-cycle-priced4", "minority-cycle-priced4")
PRESSURE = ("slot4", "linked4", "minority4")
LIMITS = (729, 728)


def design():
    # Freeze query order, including repeat probes, independently of the new data.
    keys = [r["id"] for r in lines(slot_dispatch.DIRECTORY / "runs.jsonl")[1:] if r["policy"] == "slot4"]
    if len(keys) != len(set(keys)) or set(keys) != set(reference()["answers"]):
        raise ValueError("unexpected control cohort")
    for mode in PANEL:
        yield mode, 1024, [*keys, REPEAT, LARGE]
    for cap in LIMITS:
        for mode in PRESSURE:
            yield mode, cap, [LARGE, REPEAT]


def control(mode):
    return "slot-cycle-priced4" if "-" in mode else mode if mode.startswith("slot") else "slot4"


def setup():
    if any(k.startswith(("TRIPLELIGHT_", "TL_")) for k in os.environ):
        raise ValueError("clear inherited experiment controls")
    os.umask(0o077)
    os.environ["RAYON_NUM_THREADS"] = "2"


def capture(args, pool, triples, schedule, *, frame_order=False):
    # The process helpers use script-relative imports.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
    from run import check_body, session

    args.private.mkdir(mode=0o700)
    origin = dict(revision=args.revision, worker_sha256=digest(args.binary.read_bytes()))
    with (args.private / "origin.json").open("x") as sink:
        print(json.dumps(origin, sort_keys=True), file=sink)
    for mode, cap, keys in schedule:
        label = f"{mode}-{cap}"
        print(label, file=sys.stderr, flush=True)
        folder = args.private / label
        folder.mkdir(mode=0o700)
        trace, budget = folder / "trace.jsonl", folder / "budget.jsonl"
        trace.touch(exist_ok=False)
        budget.touch(exist_ok=False)
        cfg = argparse.Namespace(store=args.store, crj=mode, dispatch_path=trace, memory_log=budget,
                                 frame="control" if frame_order else None, frame_order=frame_order,
                                 timeout=60, grace=2, startup_timeout=200, cache_mb=1024, memory_mb=cap,
                                 max_bytes=536870912, max_rows=1_000_000,
                                 expected_triples=triples)
        with ((folder / "attempts.jsonl").open("x") as sink, trace.open() as events,
              session("ids", args.binary, cfg) as worker):
            for key in keys:
                if args.stop_before is not None and time.time() >= args.stop_before:
                    raise TimeoutError("no new starts after the reserved window")
                case = pool[key]
                sample, body = worker.ask(case.query)
                if body is not None:
                    sample["ordered_raw"] = digest(body)
                    sample.update(check_body(body, case.variables, cfg.max_rows, sample.get("id_rows")))
                del body
                sample.update(id=key, batches=[json.loads(line) for line in events.readlines()])
                print(json.dumps(sample), file=sink, flush=True)
            finish(worker)


def fields(mode, fallback):
    if fallback:
        return slot_pressure.COUNTS + ("replay_bytes",)
    return SHAPE + slot_dispatch.metrics(control(mode)) + PROBES


def project(binary, private):
    origin = json.loads((private / "origin.json").read_bytes())
    if origin != dict(revision=REVISION, worker_sha256=digest(binary.read_bytes())):
        raise ValueError("worker changed after capture")
    ledger = dict(v=1, **origin, manifest_sha256=MANIFEST, logs={}, runs=[])
    for mode, cap, keys in design():
        label = f"{mode}-{cap}"
        folder = private / label
        attempts, budget = folder / "attempts.jsonl", folder / "budget.jsonl"
        ledger["logs"][label] = [digest(p.read_bytes()) for p in (attempts, budget)]
        reports = records(budget, len(keys), cap)
        for key, sample, report in zip(keys, lines(attempts), reports, strict=True):
            batch, = [b for b in sample["batches"] if b["eligible"] is True]
            if key == PREFIX:
                first, fixed = sample["batches"]
                if (first != batch or fixed["eligible"] is not False or fixed["reason"] != "fixed"
                        or fixed["rows"] != batch["retained_rows"]):
                    raise ValueError("incorrect downstream grounded filter")
            elif len(sample["batches"]) != 1:
                raise ValueError("unexpected extra path stage")
            if (sample["id"] != key or batch["strategy"] != mode or batch["predicate_known"] is not True
                    or batch["inverse"] is not False or (sample.get("typed") and sample["typed"][0] != sample["id_rows"])):
                raise ValueError("unexpected strategy, orientation, row count or request")
            row = dict(id=key, policy=mode, memory_mib=cap, start=sample["start"], memory=report,
                       status=sample["status"], typed=sample.get("typed"), ordered_raw=sample.get("ordered_raw"),
                       fallback=batch["fallback"], reason=batch["reason"],
                       counters={k: batch[k] for k in fields(mode, batch["fallback"])})
            for name in ("retained_rows", "marked_rows", "complement"):
                if name in batch:
                    row[name] = batch[name]
            ledger["runs"].append(row)
    return ledger


def signature(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value)


def expected_survivors(prefix):
    failure = json.loads((DIRECTORY / "prefix-attempt.json").read_bytes())
    if (not signature(failure.get("log_sha256"))
            or failure != dict(case=PREFIX, input_sha256=PREFIX_SHA256, heap_mib=768,
                               exit_code=3, log_sha256=failure["log_sha256"], status="no_certificate")):
        raise ValueError("missing or altered prefix attempt")
    old = reference()
    identity = set(old) - {"answers", "query_sha256", "suite", "heap_mib", "timestamp", "java"}
    if (set(prefix) != set(old) | {"original_sha256"} or any(prefix[k] != old[k] for k in identity)
            or prefix["original_sha256"] != old["query_sha256"][PREFIX]
            or prefix["suite"] != "closure-prefix-125-v1" or prefix["query_sha256"] != {PREFIX: PREFIX_SHA256}
            or set(prefix["answers"]) != {PREFIX}):
        raise ValueError("unexpected independent prefix reference")
    n, digest = prefix["answers"][PREFIX]
    if type(n) is not int or n < old["answers"][PREFIX][0] or not signature(digest):
        raise ValueError("invalid prefix answer")
    return {k: pair[0] for k, pair in (old["answers"] | prefix["answers"]).items()}


def check_masks(row, retained, positive):
    n, distinct = row["counters"]["rows"], row["counters"]["pairs"]
    p, mode = row["retained_rows"], row["policy"]
    if (type(p) is not int or not positive <= p <= n-distinct+positive or p != retained
            or (positive == 0) != (p == 0) or (positive == distinct) != (p == n)):
        raise ValueError("surviving multiplicities disagree")
    if mode.startswith("slot"):
        return
    reverse = mode.startswith("minority") and 2*p > n
    marked = n-p if reverse else p
    if row["complement"] is not reverse or type(row["marked_rows"]) is not int or row["marked_rows"] != marked:
        raise ValueError("incorrect occurrence side or cardinality")


def verify(ledger):
    previous = read_ledger(slot_dispatch.DIRECTORY / "runs.jsonl")
    pressure = lines(slot_dispatch.DIRECTORY / "pressure.jsonl")
    slot_pressure.verify(previous, pressure)
    controls = {(r["policy"], r["id"]): r for r in previous["runs"]}
    partial, = [r for r in pressure if r["memory_mib"] == 728 and r["policy"] == "slot4"]
    positive = {r["id"]: r["positive"] for r in lines(RESULTS / "signs" / "predictions.jsonl")}
    if (set(ledger) != {"v", "revision", "worker_sha256", "manifest_sha256", "logs", "runs"}
            or type(ledger["v"]) is not int or ledger["v"] != 1 or ledger["revision"] != REVISION
            or ledger["manifest_sha256"] != MANIFEST or not signature(ledger["worker_sha256"])
            or set(ledger["logs"]) != {f"{mode}-{cap}" for mode, cap, _ in design()}
            or any(type(v) is not list or len(v) != 2 or not all(map(signature, v)) for v in ledger["logs"].values())):
        raise ValueError("invalid linked worker or log metadata")
    requests = ((mode, cap, i, key) for mode, cap, keys in design() for i, key in enumerate(keys, 1))
    summary = {}
    survivors = expected_survivors(json.loads((DIRECTORY / "prefix.json").read_bytes()))
    for row, (mode, cap, i, key) in zip(ledger["runs"], requests, strict=True):
        ref = controls[control(mode), key]
        fallback = ref["peak_bytes"] > cap << 20
        expected = {"id", "policy", "memory_mib", "start", "status", "typed", "ordered_raw",
                    "memory", "counters", "fallback", "reason"}
        if not fallback:
            expected.add("retained_rows")
            if not mode.startswith("slot"):
                expected.update(("marked_rows", "complement"))
        if (set(row) != expected or row["id"] != key or row["policy"] != mode
                or type(row["memory_mib"]) is not int or row["memory_mib"] != cap
                or type(row["start"]) is not int or row["start"] != 1
                or row["fallback"] is not fallback or row["reason"] != ("capacity" if fallback else "eligible")):
            raise ValueError("incorrect request sequence, restart or admission")
        memory, stage = row["memory"], row["counters"]
        validate(memory, i, cap)
        target = partial | {"replay_bytes": 0} if fallback else ref
        if (set(stage) != set(fields(mode, fallback))
                or any(type(n) is not int or n != target[k] for k, n in stage.items())
                or stage["peak_bytes"] > memory["peak_reserved_bytes"]
                or (fallback and not memory["refusals"])):
            raise ValueError("changed schedule or missing query reservations")
        if row["status"] == "ok":
            if (row["typed"] != ref["typed"] or type(row["typed"][0]) is not int
                    or row["ordered_raw"] != ref["ordered_raw"]):
                raise ValueError("answer mismatch")
        elif (not fallback or row["status"] not in ("timeout", "memory_limit")
              or row["typed"] is not None or row["ordered_raw"] is not None):
            raise ValueError("unexpected or partial failure")
        if not fallback:
            check_masks(row, survivors[key], positive[key])
        group = "pressure" if cap != 1024 else "repeat" if i > len(positive) else "cohort"
        totals = summary.setdefault(group, {}).setdefault(mode, Counter())
        totals[row["status"]] += 1
        totals["answers"] += row["typed"][0] if row["typed"] else 0
        totals["input_rows"] += stage["rows"]
        totals["events"] += stage["events"]
        totals["edges"] += stage["edges"]
        totals["retained_rows"] += row.get("retained_rows", 0)
        if "marked_rows" in row:
            totals["marked_rows"] += row["marked_rows"]
            totals["complements"] += int(row["complement"])
            totals["mask_words"] += (stage["rows"]+31)//32
        for name in ("materialized_rows", "flat_rows", "spill_bytes", "aborted_spill_bytes", "refusals", "unwound_bytes"):
            totals[name] += memory[name]
        totals["peak_reserved_bytes"] = max(totals["peak_reserved_bytes"], memory["peak_reserved_bytes"])
        totals["peak_crj_bytes"] = max(totals["peak_crj_bytes"], stage["peak_bytes"])
    return dict(attempts=len(ledger["runs"]), retained=survivors, **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("source", "store", "binary", "private"):
        private.add_argument(key, type=Path)
    private.add_argument("--revision", required=True, choices=[REVISION])
    private.add_argument("--stop-before", type=float, help="last permitted start in Unix seconds")
    pack = commands.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("private", type=Path)
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "capture":
        setup()
        pool = {c.key: c for c in cohort(args.source, args.store, "original")}
        capture(args, pool, reference()["expected_triples"], design())
    elif args.action == "project":
        ledger = project(args.binary, args.private)
        verify(ledger)
        rows = ledger.pop("runs")
        for row in [ledger, *rows]:
            print(json.dumps(row, sort_keys=True))
    else:
        print(json.dumps(verify(read_ledger(DIRECTORY / "runs.jsonl")), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
