"""Profile-then-probe direction maps with separate arbitrary query inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import place_points as supported
from place_points import audit, campaign, model, tx
from directory_design import GRAPHS, RATE, example, sequence
from directory_model import MODES, ceiling, reference


def inputs(name):
    rows, p, prior, future = example(name)
    caps, direct, _, source, _ = supported.setup(rows, [])
    profile, requests = sequence(p, prior, future)
    identity = dict(graph=name, source=source, profile=sha256(profile).hexdigest(),
                    sequence=sha256(requests).hexdigest())
    return rows, prior, future, caps, direct, profile, requests, identity


def lineage(worker):
    here = Path(__file__).resolve().parent
    meta = supported.lineage(worker, False)
    meta["schema"] = "arbitrary-lookup-1"
    for file in ("directory_design.py", "directory_model.py", "directory_points.py",
                 "directory_cut.py", "staircase.py"):
        meta["scripts"][file] = audit.digest(here/file)
    meta["pin"] = "723ec3c0bf4967f0dcac1aa8eb1bcddb9d95f1a6"
    return meta


def collect(record, worker, folder):
    rows, _, _, caps, source, histogram, requests, identity = inputs(record["graph"])
    path, image, hist = folder/"spo", folder/"private", folder/"training"
    path.write_bytes(source)
    hist.write_bytes(histogram)
    record.update(identity)
    calls = record["cases"]
    tx.invoke(calls, "build", worker, "native", path, "-", image, *caps, *model.ceiling(*caps),
              feed=tx.source(rows, "pos"))
    record["image"] = audit.digest(image)
    k = len(histogram)//12
    for mode in MODES:
        campaign.check_space(folder)
        cap = ceiling(caps[0], mode, k, image.stat().st_size)
        try:
            tx.invoke(calls, mode, worker, "forecast", image, *caps, k, hist, cap,
                      mode, RATE, feed=requests)
        except (ValueError, OSError) as error:
            calls.setdefault(mode, {})["error"] = tx.description(error)
    if (audit.digest(path), audit.digest(hist), audit.digest(image)) != (
            record["source"], record["profile"], record["image"]):
        raise ValueError("changed inputs")


def run(output, worker):
    meta = lineage(audit.digest(worker))
    with output.open("x") as out:
        def put(record):
            print(json.dumps(record, separators=(",", ":")), file=out, flush=True)
        put(dict(start=campaign.now(), meta=meta))
        for name in GRAPHS:
            record = dict(graph=name, cases={})
            try:
                campaign.check_space(output.parent)
                with tempfile.TemporaryDirectory(dir=output.parent) as folder:
                    collect(record, worker, Path(folder))
            except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
                record["error"] = tx.description(error)
            put(dict(record, rss=tx.memory()))
        if lineage(audit.digest(worker)) != meta:
            raise ValueError("changed binary")
        put(dict(finish=campaign.now()))


def compare(record):
    name = record["graph"]
    rows, prior, demand, caps, _, profile, requests, identity = inputs(name)
    calls = record["cases"]
    if any(record[key] != val for key, val in identity.items()) or list(calls) != ["build", *MODES]:
        raise ValueError("inputs or stages")
    if not 0 < record["rss"] < audit.RSS or any(
            c["status"] or not 0 < c["rss"] < audit.RSS for c in calls.values()):
        raise ValueError("worker failure")
    size = calls["build"]["bill"]["bytes"]
    k = len(profile)//12
    expected, cache = reference(rows, prior, demand, RATE)
    uniform = min(expected[key]["applied"] for key in MODES[:2])
    for mode in MODES:
        c = calls[mode]["bill"]
        limit = ceiling(caps[0], mode, k, size)
        model.expect(c, vectors=limit, ready=1, verified=1, restored=size, rows=len(rows),
                     check_reads=calls["posting"]["bill"]["check_reads"],
                     demand=sum(map(sum, prior)), requests=len(requests)//9,
                     rent=RATE*expected[mode]["resident"], **expected[mode])
        if c["peak"] + size + (16 << 20) > limit or c["planner_peak"] > c["peak"]:
            raise ValueError("memory")
        if c["resident"] != (4*c["records"] + 8*c["words"] if mode.startswith("forest") else c["resident0"]):
            raise ValueError("storage")
        if name == "same" and mode in MODES[2:] and c["applied"] != c["forecast"]:
            raise ValueError("forecast mismatch")
        plan = c["planner_vectors"] + c["planner_reads"]
        gross = uniform-c["applied"]
        bench = cache.get(mode, 0)
        print(name, mode, len(rows), c["requests"], c.get("forecast", "-"), c["applied"],
              c["reads"], gross, plan, gross-plan, bench, bench-c["applied"]-plan if mode in cache else "-",
              c["resident"], c["peak"], c["visits"], calls[mode]["rss"])


def inspect(path):
    first, *body, end = map(json.loads, path.read_text().splitlines())
    if lineage(first["meta"]["worker"]) != first["meta"] or not end["finish"]:
        raise ValueError("lineage")
    print("graph mode n requests predicted service reads gain planning net cache net_cache tags peak visits rss")
    failed = 0
    for name, row in zip(GRAPHS, body, strict=True):
        if row["graph"] != name:
            raise ValueError("graph")
        if "error" in row or any("error" in c for c in row["cases"].values()):
            print(name, "failure", row.get("error", "worker"))
            failed += 1
        else:
            compare(row)
    print("graphs", len(body), "failed", failed)
    if failed:
        raise ValueError("retained failures")


def smoke(worker):
    from struct import pack
    from turn_points import synthetic
    rows = synthetic("all-gaps")
    p = sorted(range(len(rows)), key=lambda i: (rows[i][1], rows[i][2], rows[i][0]))
    prior = [[1, 3] if i % 5 == 0 else [2, 0] for i in range(len(p))]
    histogram, queries = sequence(p, prior, prior)
    k = len(histogram)//12
    caps, direct, *_ = supported.setup(rows, [])
    expected, _ = reference(rows, prior, prior, RATE)
    with tempfile.TemporaryDirectory() as tmp:
        spo, image, hist = Path(tmp)/"spo", Path(tmp)/"private", Path(tmp)/"hist"
        spo.write_bytes(direct)
        hist.write_bytes(histogram)
        model.run(worker, "native", spo, "-", image, *caps, *model.ceiling(*caps),
                  feed=tx.source(rows, "pos"))
        for mode in MODES:
            limit = ceiling(caps[0], mode, k, image.stat().st_size)
            args = [worker, "forecast", image, *caps, k, hist]
            model.run(*args, limit-1, mode, RATE, feed=b"", failure="insufficient forecast allowance")
            model.run(*args, limit, mode, RATE, feed=queries[:-1], failure="UnexpectedEof")
            model.run(*args, limit, mode, RATE, feed=pack("<IIB", 0, 0xffffffff, 0), failure="wrong answer")
            result = model.run(*args, limit, mode, RATE, feed=queries)
            model.expect(result, verified=1, vectors=limit, **expected[mode])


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
