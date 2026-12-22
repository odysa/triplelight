"""Stronger immutable worker controls for the known-input interface."""

import argparse
import json
from pathlib import Path
from random import Random
import tempfile

import place_design as design
import window_points as previous
from window_points import audit, campaign, model, setup, tx
from window_oracle import book, ceiling, check, movement

WORKER = "eff108050dee61b9f01f6d9eb7a1e94c89a67f1e"
SEED = 0x290b4a075fca56
MODES = {"answers": 8, "cache": 9, "window": 5, "stay": 7}
CASES = ("empty", "singleton", "interleaved", "reverse-order", "shared-4", "terminal",
         "hash-clash", "wide-repeat") + tuple(f"{n}-{r}" for n in (2, 79, 265, 2053)
                                               for r in (1, 3, 11, 31))


def inputs(name):
    if name in previous.CASES:
        return previous.sample(name)
    n, repeat = map(int, name.split("-"))
    rng = Random(SEED+n)
    p = list(range(n))
    rng.shuffle(p)
    roles = [(t, False) for t in range(n)]
    roles += [(rng.randrange(n), True) for _ in range(1+n//4)]
    if n == 265:
        roles = roles[:19]*4 + roles[-17:]*32
    rng.shuffle(roles)
    return design.rows_of(p), design.profile(p, roles), repeat


def cap(n, q, repeat, size, mode):
    if mode == "cache":
        plan = 12*q + 4*q*(repeat > 1)
    elif mode == "answers":
        u = min(n, q)
        plan = 12*q + (book(u)+16*u+4*q if n > 1 else 0)
    else:
        return ceiling(n, q, repeat, size, mode)
    return size+(16 << 20)+max(movement.vector_bytes(n), plan)


def lineage(worker):
    meta = previous.lineage(worker, False)
    meta["schema"] = "known-answers-1"
    meta["scripts"]["answer_points.py"] = audit.digest(Path(__file__))
    meta["source_pin"] = WORKER
    return meta


def exercise(folder, worker, row):
    rows, trace, repeat = inputs(row["graph"])
    caps, direct, raw, source, digest = setup(rows, trace)
    path, image = folder/"source", folder/"private"
    path.write_bytes(direct)
    calls = row["cases"]
    tx.invoke(calls, "build", worker, "native", path, "-", image, *caps,
              *model.ceiling(*caps), feed=tx.source(rows, "pos"))
    row.update(source=source, trace=digest, image=audit.digest(image))
    for mode in MODES:
        campaign.check_space(folder)
        limit = cap(caps[0], len(trace), repeat, image.stat().st_size, mode)
        try:
            tx.invoke(calls, mode, worker, "place", image, *caps, len(trace), repeat,
                      limit, mode, feed=raw)
        except (ValueError, OSError) as error:
            calls.setdefault(mode, {})["error"] = tx.description(error)
    if audit.digest(path) != source or audit.digest(image) != row["image"]:
        raise ValueError("input changed")


def run(output, worker):
    meta = lineage(audit.digest(worker))
    with output.open("x") as out:
        def put(record):
            print(json.dumps(record, separators=(",", ":")), file=out, flush=True)
        put(dict(start=campaign.now(), meta=meta))
        for graph in CASES:
            row = dict(graph=graph, cases={})
            try:
                campaign.check_space(output.parent)
                with tempfile.TemporaryDirectory(dir=output.parent) as temp:
                    exercise(Path(temp), worker, row)
            except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
                row["error"] = tx.description(error)
            put(dict(row, rss=tx.memory()))
        if meta != lineage(audit.digest(worker)):
            raise ValueError("worker changed")
        put(dict(finish=campaign.now()))


def verify(row):
    graph = row["graph"]
    rows, trace, repeat = inputs(graph)
    n, q = len(rows), len(trace)
    caps, _, _, source, digest = setup(rows, trace)
    if row["source"] != source or row["trace"] != digest or not 0 < row["rss"] < audit.RSS:
        raise ValueError("input or driver changed")
    calls = row["cases"]
    if list(calls) != ["build", *MODES] or any(
            c["status"] or not 0 < c["rss"] < audit.RSS for c in calls.values()):
        raise ValueError("worker or missing stages")
    size = calls["build"]["bill"]["bytes"]
    oracle, _ = check(rows, trace, repeat)
    posting = oracle["stay"]["applied"]
    oracle["cache"] = dict(reads=posting//repeat, memo=4*q*repeat if repeat > 1 else 0,
                           applied=posting//repeat+(4*q*repeat if repeat > 1 else 0),
                           planner_reads=0, planner_vectors=0, selector=0)
    oracle["answers"] = dict(reads=0, applied=4*q*repeat if n > 1 else 0,
                             memo=4*q*repeat if n > 1 else 0, selector=0)
    bills = {key: calls[key]["bill"] for key in MODES}
    for key, actual in bills.items():
        limit = cap(caps[0], q, repeat, size, key)
        model.expect(actual, bytes=size, rows=n, vectors=limit, restored=size, verified=1,
                     probes=q*repeat, trace=12*q, replay=12*q*repeat, order=MODES[key],
                     check_reads=bills["stay"]["check_reads"], **oracle[key])
        if key in ("cache", "answers"):
            model.expect(actual, fields0=0, fields1=0, lines0=0, lines1=0)
        if size+(16 << 20)+actual["data_peak"] > limit:
            raise ValueError("capacity")
    total = {key: b["planner_reads"]+b["planner_vectors"]+b["applied"] for key, b in bills.items()}
    if total["answers"] >= total["window"] and q:
        raise ValueError("strict charge inequality")
    for key in ("answers", "cache"):
        if bills[key]["data_peak"] > bills["window"]["data_peak"]:
            raise ValueError("space inequality")
    a = bills["answers"]
    print(graph, n, q, repeat, *(total[k] for k in MODES), a["planner_reads"],
          a["planner_vectors"], *(bills[k]["data_peak"] for k in MODES), calls["answers"]["rss"])


def inspect(path):
    first, *body, end = map(json.loads, path.read_text().splitlines())
    if lineage(first["meta"]["worker"]) != first["meta"] or not end["finish"]:
        raise ValueError("lineage")
    print("graph n q repeats answers cache window stay packed vectors answers_B cache_B window_B stay_B rss")
    failed = 0
    for name, row in zip(CASES, body, strict=True):
        if row["graph"] != name:
            raise ValueError("graph")
        if "error" in row or any("error" in s for s in row["cases"].values()):
            print(name, "failed", row.get("error", "worker"))
            failed += 1
        else:
            verify(row)
    print("graphs", len(body), "failed", failed)
    if failed:
        raise ValueError("retained failures")


def smoke(worker):
    rows, trace, repeat = inputs("terminal")
    caps, data, raw, _, _ = setup(rows, trace)
    with tempfile.TemporaryDirectory() as temp:
        image, spo = Path(temp)/"private", Path(temp)/"spo"
        spo.write_bytes(data)
        model.run(worker, "native", spo, "-", image, *caps,
                  *model.ceiling(*caps), feed=tx.source(rows, "pos"))
        for mode in MODES:
            limit = cap(caps[0], len(trace), repeat, image.stat().st_size, mode)
            args = [worker, "place", image, *caps, len(trace), repeat]
            model.run(*args, limit-1, mode, feed=b"", failure="insufficient placement allowance")
            wrong = raw[:4]+bytes([raw[4]^1])+raw[5:]
            model.run(*args, limit, mode, feed=wrong, failure="invalid orientation trace or price")
            model.expect(model.run(*args, limit, mode, feed=raw), verified=1, vectors=limit)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--worker", type=Path)
    args = cli.parse_args()
    if args.worker:
        smoke(args.worker)
        run(args.output, args.worker)
    inspect(args.output)


if __name__ == "__main__":
    main()
