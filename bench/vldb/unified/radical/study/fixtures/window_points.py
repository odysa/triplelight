"""Run and validate exactly priced sparse reversals against raw-cycle controls."""

import argparse
import json
from pathlib import Path
import tempfile

import place_points as prior
from place_points import audit, campaign, model, setup, tx
from window_design import CASES, UNSEEN, sample
from window_oracle import ceiling, check

MODES = ("window", "single", "stay")
HERE = Path(__file__).resolve().parent


def lineage(worker, unseen):
    record = prior.lineage(worker, unseen)
    record["schema"] = "sparse-requests-1"
    for name in ("window_design.py", "window_points.py", "window_oracle.py", "staircase.py"):
        record["scripts"][name] = audit.digest(HERE/name)
    return record


def exercise(folder, worker, entry):
    rows, requests, repeat = sample(entry["graph"])
    caps, direct, raw, source, trace = setup(rows, requests)
    path, image = folder/"spo", folder/"image"
    path.write_bytes(direct)
    calls = entry["cases"]
    tx.invoke(calls, "build", worker, "native", path, "-", image,
              *caps, *model.ceiling(*caps), feed=tx.source(rows, "pos"))
    entry.update(source=source, trace=trace, image=audit.digest(image), n=len(rows),
                 records=len(requests), repeats=repeat)
    for mode in MODES:
        campaign.check_space(folder)
        limit = ceiling(caps[0], len(requests), repeat, image.stat().st_size, mode)
        try:
            tx.invoke(calls, mode, worker, "place", image, *caps, len(requests), repeat,
                      limit, mode, feed=raw)
        except (ValueError, OSError) as error:
            calls.setdefault(mode, {})["error"] = tx.description(error)
    if audit.digest(path) != source or audit.digest(image) != entry["image"]:
        raise ValueError("changed input")


def run(args):
    registration = lineage(audit.digest(args.worker), args.unseen)
    with args.output.open("x") as out:
        def put(row):
            print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
        put(dict(start=campaign.now(), meta=registration))
        for name in UNSEEN if args.unseen else CASES:
            row = dict(graph=name, cases={})
            try:
                campaign.check_space(args.output.parent)
                with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
                    exercise(Path(tmp), args.worker, row)
            except (ValueError, OSError, KeyError, TypeError, IndexError) as e:
                row["error"] = tx.description(e)
            put(dict(row, rss=tx.memory()))
        if lineage(audit.digest(args.worker), args.unseen) != registration:
            raise ValueError("worker changed")
        put(dict(finish=campaign.now()))


def verify(entry):
    graph = entry["graph"]
    rows, requests, repeat = sample(graph)
    caps, _, _, source, trace = setup(rows, requests)
    n, q = len(rows), len(requests)
    if (entry["source"], entry["trace"], entry["n"], entry["records"], entry["repeats"]) != (
            source, trace, n, q, repeat):
        raise ValueError("changed input")
    records = entry["cases"]
    if list(records) != ["build", *MODES] or not 0 < entry["rss"] < audit.RSS:
        raise ValueError("driver or missing phases")
    if any(row["status"] or not 0 < row["rss"] < audit.RSS for row in records.values()):
        raise ValueError("worker refusal")
    size = records["build"]["bill"]["bytes"]
    expected, old = check(rows, requests, repeat)
    lead = records["window"]["bill"]
    for mode in MODES:
        result = records[mode]["bill"]
        limit = ceiling(caps[0], q, repeat, size, mode)
        model.expect(result, verified=1, restored=size, bytes=size, rows=n, trace=12*q,
                     replay=12*q*repeat, order=5+MODES.index(mode), probes=q*repeat,
                     vectors=limit, check_reads=lead["check_reads"], **expected[mode])
        if result["planner_peak"] > result["data_peak"] or result["data_peak"] + size + (16 << 20) > limit:
            raise ValueError("reported memory")
        if max(result["resident0"], result["resident1"]) + 12*q > result["data_peak"]:
            raise ValueError("unfunded replay")
    plan = lead["planner_vectors"] + lead["planner_reads"]
    posting = old["posting"]
    uniform = min(posting, old["subject"])
    gain = uniform-lead["applied"]
    reuse = "never" if gain <= 0 else str(plan//gain+1)
    print(graph, n, q, repeat, posting, old["subject"], old["tagged"],
          lead["independent"], lead["window"], gain, plan, plan-gain, reuse)
    fields = ("groups", "positive", "forced", "selected", "visits", "planner_reads",
              "planner_vectors", "data_peak", "resident0", "writes0", "lines0", "check_reads")
    return (graph, *(lead[key] for key in fields), size, records["window"]["rss"], entry["rss"])


def inspect(path):
    first, *body, end = map(json.loads, path.read_text().splitlines())
    meta = first["meta"]
    if lineage(meta["worker"], meta["hidden"]) != meta or not end["finish"]:
        raise ValueError("lineage")
    print("graph n q repeats posting subject dense single window gain planning net_debit reuse")
    details = []
    for name, row in zip(UNSEEN if meta["hidden"] else CASES, body, strict=True):
        if row["graph"] != name:
            raise ValueError("wrong graph")
        if "error" in row or any("error" in c for c in row["cases"].values()):
            print(name, "failure", row.get("error", "worker"))
        else:
            details.append(verify(row))
    print("graph groups positive forced selected visits packed vectors peak resident stores lines opening image rss driver")
    for line in details:
        print(*line)
    print("graphs", len(body), "failed", len(body)-len(details))
    if len(body) != len(details):
        raise ValueError("worker failures")


def smoke(worker):
    from turn_points import synthetic
    rows = synthetic("all-gaps")
    p = sorted(range(len(rows)), key=lambda i: (rows[i][1], rows[i][2], rows[i][0]))
    trace = [(y, x, 1) if x % 3 else (x, y, 0) for x, y in enumerate(p)]
    caps, data, raw, _, _ = setup(rows, trace)
    expect, _ = check(rows, trace, 15)
    with tempfile.TemporaryDirectory() as tmp:
        path, image = Path(tmp)/"spo", Path(tmp)/"image"
        path.write_bytes(data)
        model.run(worker, "native", path, "-", image, *caps,
                  *model.ceiling(*caps), feed=tx.source(rows, "pos"))
        for mode in MODES:
            limit = ceiling(caps[0], len(trace), 15, image.stat().st_size, mode)
            args = [worker, "place", image, *caps, len(trace), 15]
            model.run(*args, limit-1, mode, feed=b"", failure="insufficient placement allowance")
            model.run(*args, limit, mode, feed=raw[:-1], failure="UnexpectedEof")
            model.run(*args, limit, mode, feed=raw+b"x", failure="extra trace bytes")
            model.run(*args, limit, mode, feed=raw[:8]+bytes([2])+raw[9:], failure="unknown probe direction")
            wrong = raw[:4]+bytes([raw[4] ^ 1])+raw[5:]
            model.run(*args, limit, mode, feed=wrong, failure="invalid orientation trace or price")
            got = model.run(*args, limit, mode, feed=raw)
            model.expect(got, vectors=limit, verified=1, **expect[mode])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--worker", type=Path)
    cli.add_argument("--unseen", action="store_true")
    args = cli.parse_args()
    if args.worker:
        smoke(args.worker)
        run(args)
    elif args.unseen:
        cli.error("--unseen requires --worker")
    inspect(args.output)


if __name__ == "__main__":
    main()
