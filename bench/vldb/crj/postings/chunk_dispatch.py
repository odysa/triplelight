"""Counter-only comparison on the ten independently checked WDBench replay inputs."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path

from ...wdbench.prepare import digest
from . import linked_dispatch as linked
from .chunk_capture import DIRECTORY, INDEX, OBSERVED, POLICIES, PROBES, REVISION, WEIGHED
from .sign_capture import PREFIX
from .sign_report import is_count

PRESSURE = ("linked", "certified", "retain")
MARK = ("retained_rows", "marked_rows", "marked_labels")
WEIGHT = (*OBSERVED[:3], *PROBES)


def schedule():
    _, _, controls = next(linked.design())
    # Preserve original cohort order and a sentinel after each full sweep.
    for arm in POLICIES:
        yield arm, 1024, controls[:-1]
    for cap in linked.LIMITS:
        for arm in PRESSURE:
            yield arm, cap, [linked.LARGE, linked.REPEAT]


def capture(args):
    linked.setup()
    pool = {c.key: c for c in linked.cohort(args.source, args.store, "original")}
    design = [(POLICIES[arm], cap, keys) for arm, cap, keys in schedule()]
    linked.capture(args, pool, linked.reference()["expected_triples"], design, frame_order=True)


def observation(arm, fallback):
    if fallback:
        return ()
    if arm in ("linked", "negative"):
        return MARK
    return (*MARK, *INDEX, *(WEIGHT if arm in WEIGHED else PREFIX[:3]))


def project_arm(ledger, private, arm, mode, cap, keys):
    label = f"{mode}-{cap}"
    attempts, budget = (private / label / name for name in ("attempts.jsonl", "budget.jsonl"))
    ledger["logs"][label] = [digest(p.read_bytes()) for p in (attempts, budget)]
    reports = linked.records(budget, len(keys), cap)
    for key, sample, memory in zip(keys, linked.lines(attempts), reports, strict=True):
        stage, = [b for b in sample["batches"] if b["eligible"] is True]
        if key == linked.PREFIX:
            first, fixed = sample["batches"]
            if (first != stage or fixed["eligible"] is not False or fixed["reason"] != "fixed"
                    or fixed["rows"] != stage["retained_rows"]):
                raise ValueError("unexpected grounded second filter")
        elif len(sample["batches"]) != 1:
            raise ValueError("unexpected extra path stage")
        if (sample["id"] != key or stage["strategy"] != mode or stage["inverse"] is not False
                or stage["predicate_known"] is not True
                or sample.get("typed") and sample["typed"][0] != sample["id_rows"]):
            raise ValueError("wrong worker request or decoded row count")
        applicable = (*MARK, *INDEX, *WEIGHT, *PREFIX[:3])
        fields = linked.fields("linked4", stage["fallback"])
        ledger["runs"].append(dict(
            id=key, arm=arm, memory_mib=cap, start=sample["start"], status=sample["status"],
            typed=sample.get("typed"), ordered_raw=sample.get("ordered_raw"), memory=memory,
            fallback=stage["fallback"], reason=stage["reason"], demand_sha256=stage["demand_sha256"],
            counters={k: stage[k] for k in fields},
            replay={k: stage[k] for k in (*applicable, "complement") if k in stage},
        ))


def project(binary, private):
    meta = json.loads((private / "origin.json").read_bytes())
    if meta != dict(revision=REVISION, worker_sha256=digest(binary.read_bytes())):
        raise ValueError("worker changed after capture")
    ledger = dict(v=1, **meta, manifest_sha256=linked.MANIFEST, logs={}, runs=[])
    for arm, cap, keys in schedule():
        project_arm(ledger, private, arm, POLICIES[arm], cap, keys)
    return ledger


def measure(row, yes, retained):
    arm = row["arm"]
    n, d = (row["counters"][name] for name in ("rows", "pairs"))
    c, w = (n+31)//32, d//32
    p, q, f, g = retained, n-retained, yes, d-yes
    overhead = d+2*c
    oracle = overhead+min(f+3*p, g+3*q)
    if arm in ("linked", "negative"):
        flip = arm == "negative"
    elif arm in ("priced", "certified", "retain"):
        flip = f+3*p > g+3*q
    else:
        flip = p > q
    marks, labels = (q, g) if flip else (p, f)
    replay = row["replay"]
    names = set(observation(arm, False))
    if (set(replay) != names | {"complement"} or not all(is_count(replay[k]) for k in names)
            or replay["complement"] is not flip or tuple(replay[k] for k in MARK) != (p, marks, labels)):
        raise ValueError("marked side, labels or multiplicities disagree with independent counts")
    if arm not in ("linked", "negative") and tuple(replay[k] for k in INDEX) != (d, labels, w):
        raise ValueError("incorrect covered labels, selected labels or bitmap words")
    reads = chunks = 0
    total = overhead+labels+3*marks
    if arm in ("bitmap", "stride"):
        if tuple(replay[k] for k in PREFIX[:3]) != (d, q, p):
            raise ValueError("full counts disagree with independent prefix")
        reads = f
        total += reads+3*w
    elif arm in WEIGHED:
        k, no, positive, reads, chunks = (replay[key] for key in WEIGHT)
        if (k != d or not (g <= no <= q and f <= positive <= p) or 2*reads > d-w
                or reads > min(f, g) or chunks > w or reads > 31*chunks + (d % 32 if chunks == w else 0)):
            raise ValueError("infeasible lower bounds or weight reads")
        if arm in ("anchored", "priced"):
            if (no, positive) != (q, p) or chunks != w or reads < min(f, g)-w:
                raise ValueError("incomplete weighing despite the full-pass policy")
        elif (g+3*(n-positive) >= f+3*positive if flip else f+3*(n-no) > g+3*no):
            raise ValueError("chosen sign is uncertified at the reported lower bounds")
        total += reads+chunks+3*w
        if (arm == "priced" and 64*total > 77*oracle
                or arm in ("certified", "retain") and 1153*total > 1387*oracle):
            raise ValueError("competitive bound failed")
    return dict(rows=n, pairs=d, marked_rows=marks, marked_labels=labels, weights=reads,
                weight_chunks=chunks, total=total, best=oracle, ratio=str(Fraction(total, oracle)))


def verify(ledger):
    past = linked.read_ledger(linked.DIRECTORY / "runs.jsonl")
    survivors = linked.verify(past)["retained"]
    controls = {(r["memory_mib"], r["id"]): r for r in past["runs"] if r["policy"] == "linked4"}
    positive = {r["id"]: r["positive"] for r in linked.lines(linked.RESULTS / "signs" / "predictions.jsonl")}
    if (set(ledger) != {"v", "revision", "worker_sha256", "manifest_sha256", "logs", "runs"}
            or not is_count(ledger["v"]) or ledger["v"] != 1 or ledger["revision"] != REVISION
            or not linked.signature(ledger["worker_sha256"]) or ledger["manifest_sha256"] != linked.MANIFEST
            or set(ledger["logs"]) != {f"{POLICIES[a]}-{cap}" for a, cap, _ in schedule()}
            or not all(type(v) is list and len(v) == 2 and all(map(linked.signature, v)) for v in ledger["logs"].values())):
        raise ValueError("unrecognized worker or private log provenance")
    expected = ((arm, cap, i, key) for arm, cap, keys in schedule() for i, key in enumerate(keys, 1))
    by_case, orders, groups, failures, repeats = {}, {}, {}, [], 0
    fields = {"id", "arm", "memory_mib", "start", "status", "typed", "ordered_raw", "memory", "fallback",
              "reason", "demand_sha256", "counters", "replay"}
    for row, (arm, cap, i, key) in zip(ledger["runs"], expected, strict=True):
        ref = controls[cap, key]
        fallback = ref["fallback"]
        if (set(row) != fields or row["id"] != key or row["arm"] != arm or not is_count(row["memory_mib"])
                or row["memory_mib"] != cap or not is_count(row["start"]) or row["start"] != 1
                or row["fallback"] is not fallback or row["reason"] != ref["reason"]
                or not linked.signature(row["demand_sha256"])):
            raise ValueError("unrecognized request, fallback or restart")
        if orders.setdefault((key, fallback), row["demand_sha256"]) != row["demand_sha256"]:
            raise ValueError("ordered demands, events or proofs differ")
        stage, memory = row["counters"], row["memory"]
        linked.validate(memory, i, cap)
        if (stage != ref["counters"] or not all(map(is_count, stage.values()))
                or stage["peak_bytes"] > memory["peak_reserved_bytes"]):
            raise ValueError("historical traversal or reservation invariant changed")
        if row["status"] == "ok":
            original = controls[1024, key]
            if (row["typed"] != original["typed"] or not is_count(row["typed"][0])
                    or row["ordered_raw"] != original["ordered_raw"]):
                raise ValueError("independent typed answer or serialized row order changed")
        elif (not fallback or row["status"] not in ("timeout", "memory_limit")
              or row["typed"] is not None or row["ordered_raw"] is not None):
            raise ValueError("incomplete or unexpected failed request")
        else:
            failures.append(dict(arm=arm, id=key, memory_mib=cap, status=row["status"]))
        if fallback:
            if not memory["refusals"] or row["replay"]:
                raise ValueError("unaccounted refusal or premature publication")
        else:
            result = measure(row, positive[key], survivors[key])
            cases = by_case.setdefault(key, {})
            if result != cases.setdefault(arm, result):
                raise ValueError("work changed on a repeated request")
        section = "pressure" if cap != 1024 else "repeat" if i > len(positive) else "cohort"
        if key == linked.REPEAT and (cap != 1024 or i > len(positive)):
            repeats += 1
        out = groups.setdefault(section, {}).setdefault(arm, Counter())
        out[row["status"]] += 1
        out["answers"] += row["typed"][0] if row["typed"] else 0
        for k in ("refusals", "materialized_rows", "spill_bytes", "aborted_spill_bytes", "unwound_bytes"):
            out[k] += memory[k]
        out["peak_reserved_bytes"] = max(out["peak_reserved_bytes"], memory["peak_reserved_bytes"])
        if not fallback:
            out.update({k: v for k, v in result.items() if k != "ratio"})
    for key, arms in by_case.items():
        if (set(arms) != set(POLICIES) or arms["stride"] != arms["bitmap"]
                or arms["certified"] != arms["retain"] or arms["certified"]["weights"] > arms["priced"]["weights"]
                or arms["anchored"]["weights"] != arms["priced"]["weights"]
                or min(arms[m]["total"] for m in ("linked", "negative")) != arms["priced"]["best"]):
            raise ValueError(f"paired controls disagree on {key}")
    return dict(attempts=len(ledger["runs"]), successful=len(ledger["runs"])-len(failures), failures=failures,
                sentinels=repeats, modeled=by_case, **groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("capture")
    for field in ("source", "store", "binary", "private"):
        run.add_argument(field, type=Path)
    run.add_argument("--revision", required=True, choices=[REVISION])
    run.add_argument("--stop-before", type=float, help="last permitted request start, Unix seconds")
    pack = sub.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("private", type=Path)
    sub.add_parser("report")
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
    elif args.action == "project":
        ledger = project(args.binary, args.private)
        verify(ledger)
        runs = ledger.pop("runs")
        for record in [ledger, *runs]:
            print(json.dumps(record, sort_keys=True, separators=(",", ":")))
    else:
        print(json.dumps(verify(linked.read_ledger(DIRECTORY / "wdbench.jsonl")), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
