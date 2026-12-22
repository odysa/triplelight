"""Verify reversible packed orientation against five independent strict feeds."""

import argparse
import json
from pathlib import Path
import tempfile

import turn_oracle as oracle
import universal_points as prior
from universal_points import tx, model, campaign, audit


PINS = {
    "generated": "cad9e401bad4fe1ec7dd9873337cd4da008ecfc4c5461a22889457cd46c54e57",
    "training": "13ea412e006f90e0c2ca2254eeae46883f0075abb6f2b67d5f1b7a4235a86e98",
}
GENERATED = (*prior.GENERATED, "all-gaps", "short", "hot-cold")
HERE = Path(__file__).resolve().parent
ROOT = tx.BASE.parent


def synthetic(name):
    if name in prior.GENERATED:
        return sorted(set(prior.example(name)))
    lengths = {
        "all-gaps": [1, 2, 3, *range(16, 34), 65],
        "short": [1, 2] * 125,
        "hot-cold": [257] * 31 + [16] * 14,
    }[name]
    n = sum(lengths)
    slots = [*range(0, n, 2), *range(1, n, 2)]
    rows, a = [], 0
    for size in lengths:
        ring = slots[a:a + size]
        for j, i in zip(ring, ring[1:] + ring[:1]):
            rows.append((i, j // 7, j))
        a += size
    return sorted(rows)


def costs(data):
    return sum(data[key] for key in ("turn_reads", "writes", "tag_reads", "tag_writes",
                                     "scratch_reads", "scratch_writes"))


def price(data):
    return 64 * (data["lines"] + data["tag_lines"])


def control(dataset):
    ledger = ROOT / ("universal-" + dataset + ".jsonl")
    if audit.digest(ledger) != PINS[dataset]:
        raise ValueError("changed control")
    return prior.records(ledger)


def meta(binary, dataset):
    return dict(schema="point-turn-1", worker=binary, dataset=dataset,
                prior=prior.meta(binary, dataset == "training"), pins=PINS,
                scripts={name: audit.digest(HERE / name) for name in (
                    "turn_oracle.py", "turn_points.py", "universal_points.py")})


def model_six(rows, image, graph, calls, args, folder):
    dims = prior.ps.profile(rows)[0]
    caps = [max(1, count) for count in dims]
    raw = folder / "spo" if graph in GENERATED else campaign.physical(args.sources, graph)
    if graph in GENERATED:
        raw.write_bytes(tx.source(rows, "spo"))
    before = audit.digest(raw)
    tx.invoke(calls, "build", args.worker, "native", raw, "-", image,
              *caps, *model.ceiling(*caps), feed=tx.source(rows, "pos"))
    digest = audit.digest(image)
    budget = model.reads(image.stat().st_size, caps, "open") + oracle.ceiling(caps[0])
    for order in model.ORDERS:
        campaign.check_space(folder)
        try:
            tx.invoke(calls, order, args.worker, "orient", image, *caps, budget, order,
                      feed=tx.source(rows, order) * len(oracle.PHASES))
        except (OSError, ValueError) as error:
            calls.setdefault(order, {})["error"] = tx.description(error)
    if before != audit.digest(raw) or digest != audit.digest(image):
        raise ValueError("input changed")
    return dict(source=before, image=digest, dims=dims, expected=oracle.prediction(rows))


def run(args):
    dataset = "training" if args.sources else "generated"
    control(dataset)
    registration = meta(audit.digest(args.worker), dataset)
    with args.ledger.open("x") as output:
        def save(record):
            print(json.dumps(record, separators=(",", ":")), file=output, flush=True)
        save(dict(meta=registration, start=campaign.now()))
        for graph in tx.REAL if args.sources else GENERATED:
            record = dict(graph=graph, cases={})
            try:
                campaign.check_space(args.ledger.parent)
                if args.sources:
                    path = campaign.physical(args.sources, graph)
                    if audit.digest(path) != audit.PANELS[graph][0]:
                        raise ValueError("changed graph")
                    rows = list(tx.RECORD.iter_unpack(path.read_bytes()))
                else:
                    rows = synthetic(graph)
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as tmp:
                    folder = Path(tmp)
                    record.update(model_six(rows, folder / "image", graph,
                                            record["cases"], args, folder))
                del rows
            except (OSError, ValueError, IndexError, KeyError, TypeError) as error:
                record["error"] = tx.description(error)
            save(dict(record, rss=tx.memory()))
        if meta(audit.digest(args.worker), dataset) != registration:
            raise ValueError("worker or controls changed")
        save(dict(finish=campaign.now()))


def threshold(debit, delta):
    return "never" if delta <= 0 else str(debit // delta + 1)


def verify(record, old):
    graph = record["graph"]
    cases = record["cases"]
    expect = record["expected"]
    n = record["dims"][0]
    caps = [max(1, count) for count in record["dims"]]
    if graph in GENERATED:
        if oracle.prediction(synthetic(graph)) != expect:
            raise ValueError("generated oracle")
    elif old is None or record["source"] != audit.PANELS[graph][0]:
        raise ValueError("unregistered graph")
    if list(cases) != ["build", *model.ORDERS] or not 0 < record["rss"] < audit.RSS:
        raise ValueError("missing stage or excessive driver memory")
    if old is not None and any(old[key] != record[key] for key in ("source", "image")):
        raise ValueError("image or source hash changed")
    for c in cases.values():
        if c["status"] or not 0 < c["rss"] < audit.RSS:
            raise ValueError("worker failure")
    built = cases["build"]["bill"]
    if old is not None and built != old["cases"]["build"]["bill"]:
        raise ValueError("construction changed")
    size = built["bytes"]
    bound = model.reads(size, caps, "open") + oracle.ceiling(caps[0])
    startup = cases["spo"]["bill"]["check_reads"]
    transition = costs(expect[1]) + costs(expect[4])
    invalidation = price(expect[1]) + price(expect[4])
    sums = [0, 0, 0]
    for order in model.ORDERS:
        b = cases[order]["bill"]
        model.expect(b, rows=n, verified=1, bytes=size, vectors=bound,
                     restored=size, check_reads=startup)
        if old is not None:
            arm = order + ("-sweep" if order in prior.DERIVED else "")
            reference = old["cases"][arm]["bill"]
            model.expect(b, reads0=reference["reads"], check_reads=reference["check_reads"])
            for k in ("scratch", "loads", "stores", "comparisons"):
                model.expect(b, **{k+"0": reference.get(k, 0)})
        for i, data in enumerate(expect):
            model.expect(b, **{f"{k}{i}": v for k, v in data.items()})
            model.expect(b, **{f"distinct{i}": n})
            for k in ("scratch", "loads", "stores", "comparisons"):
                model.expect(b, **{k+str(i): b[k+"0"]})
            used = max(data["peak"], b[f"scratch{i}"] + data["resident"])
            if used + size + (16 << 20) > bound:
                raise ValueError("unfunded transient")
        model.expect(b, reads4=b["reads0"], reads3=b["reads1"])
        r, q, m = [b["reads" + str(i)] for i in range(3)]
        for i, value in enumerate((r, q, m)):
            sums[i] += value
        print(graph, order, r, q, m, q-r, threshold(transition, r-q),
              threshold(transition+invalidation, r-q), cases[order]["rss"])
    print(graph, "six", *sums, sums[1]-sums[0], threshold(transition, sums[0]-sums[1]),
          threshold(transition+invalidation, sums[0]-sums[1]), "-")
    return (graph, n, size, startup, bound, transition, invalidation, expect[1]["fields"],
            expect[1]["writes"], expect[1]["lines"], sum(map(costs, expect)),
            sum(map(price, expect)), record["rss"])


def inspect(path):
    first, *body, end = map(json.loads, path.read_text().splitlines())
    info = first["meta"]
    dataset = info["dataset"]
    if meta(info["worker"], dataset) != info or not end["finish"]:
        raise ValueError("changed lineage")
    baseline = control(dataset)
    summaries = []
    print("graph order posting subject even delta repeat0 repeat1 rss")
    n = 0
    for entry, graph in zip(body, tx.REAL if dataset=="training" else GENERATED, strict=True):
        if entry["graph"] != graph:
            raise ValueError("graph order")
        if "error" in entry or any("error" in call for call in entry["cases"].values()):
            n += 1
            print(graph, "failure", entry.get("error", "call"))
        else:
            summaries.append(verify(entry, baseline.get(graph)))
    print("graph n image opening bound two_moves two_dirty fields writes lines all_moves all_dirty driver")
    for summary in summaries:
        print(*summary)
    print("graphs", len(body), "failed", n)
    if n:
        raise ValueError("registered failures")


def smoke(worker):
    rows = synthetic("all-gaps")
    expected = oracle.prediction(rows)
    dims = prior.ps.profile(rows)[0]
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "turn"
        path = Path(tmp) / "rows"
        path.write_bytes(tx.source(rows, "spo"))
        data = model.run(worker, "native", path, "-", image, *dims, *model.ceiling(*dims),
                         feed=tx.source(rows, "pos"))
        ceiling = data["open_vectors"] + oracle.ceiling(len(rows))
        for key in model.ORDERS:
            args = [worker, "orient", image, *dims]
            model.run(*args, ceiling - 1, key, feed=b"", failure="insufficient orientation allowance")
            feed = tx.source(rows, key) * 5
            model.run(*args, ceiling, key, feed=feed[:-1], failure="UnexpectedEof")
            model.run(*args, ceiling, key, feed=feed+b"0", failure="excess reference bytes")
            result = model.run(*args, ceiling, key, feed=feed)
            model.expect(result, vectors=ceiling, verified=1, restored=image.stat().st_size)
            for i, step in enumerate(expected):
                model.expect(result, **{f"{k}{i}": v for k, v in step.items()})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger", type=Path)
    cli.add_argument("--worker", type=Path)
    cli.add_argument("--sources", type=Path)
    args = cli.parse_args()
    if args.worker:
        smoke(args.worker)
        run(args)
    elif args.sources:
        cli.error("--sources requires --worker")
    inspect(args.ledger)


if __name__ == "__main__":
    main()
