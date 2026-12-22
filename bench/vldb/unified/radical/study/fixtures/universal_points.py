"""Verify all six strict orders using one budget for opening and navigation."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import tempfile

import sweep_points as ps
from sweep_points import tx, audit, campaign, model


GENERATED = (*ps.GENERATED, "row-tie", "row-plus", "object-tie", "object-plus", "ties", "one-object")
DERIVED = ("sop", "pso", "osp")
PINS = {
    "generated": "16bf642e1966872786b0d5ffafaa53542208b71b4d03d0a78f966940a2ead900",
    "training": "6e06fbd66e5b501946129fe509e65e5b6cd7cffbf5c5d51f3b3849044da0c9c9",
}


def example(name):
    if name in ps.GENERATED:
        return ps.example(name)
    if name == "one-object":
        return [(i % 5, model.HIGH - i, 17) for i in range(1031)]
    if name == "ties":
        p = [0, 1 << 63, model.HIGH]
        o = [model.HIGH, 0, 1]
        return [(i // 6, p[i % 3], o[(i // 3) % 3]) for i in range(2049)]
    size = 127 if name.endswith("tie") else 128
    n = 127 * 128
    if name.startswith("row-"):
        return [(i // size, i % size, model.HIGH - i) for i in range(n)]
    if name.startswith("object-"):
        return [(model.HIGH - i, i % size, i // size) for i in range(n)]
    raise ValueError("unknown graph")


def profile(rows):
    dims, by_p = ps.profile(rows)
    subjects = Counter(s for s, _, _ in rows)
    objects = Counter(o for _, _, o in rows)
    sizes = Counter(o for p, o in {(p, o) for _, p, o in rows})
    by_s = Counter((m, m) for m in subjects.values())
    by_o = Counter((sizes[o], m) for o, m in objects.items())

    def entries(hist):
        return [[d, n, k] for (d, n), k in sorted(hist.items())]

    return dict(dims=dims, labels=sum(sizes.values()), objects=len(objects),
                sop=entries(by_s), pso=by_p, osp=entries(by_o))


def expected(info, order):
    if order == "pso":
        return ps.shape(info["dims"], info[order])
    n, s, p = info["dims"]
    d, o = info["labels"], info["objects"]
    hist = info[order]
    w = (n + 63) // 64
    k = w // 2
    if sum(m * count for _, m, count in hist) != n:
        raise ValueError("changes row count")
    if sum(count for _, _, count in hist) != (s if order == "sop" else o):
        raise ValueError("different outer groups")
    if sum(width * count for width, _, count in hist) != (n if order == "sop" else d):
        raise ValueError("different crossings")
    bill = dict(scratch=0, staged=0, peak_runs=0, local_rows=0, sorted=0,
                inline_keys=0, inline_rows=0, heap_keys=0, heap_rows=0,
                bitmap_keys=0, bitmap_rows=0)
    if min(s, p, o) <= 1:
        bill["local_rows"] = n
    else:
        bill["scratch"] = 8 * min(w, 2 * (d if order == "sop" else p))
        for degree, rows, copies in hist:
            route = "inline" if degree == 1 else "heap" if degree <= k else "bitmap"
            bill[route + "_keys"] += copies
            bill[route + "_rows"] += rows * copies
            if route == "heap":
                bill["peak_runs"] = max(bill["peak_runs"], degree)
                if order == "osp":
                    bill["staged"] += degree * copies
        bill["sorted"] = bill["heap_rows"] + bill["bitmap_rows"]
    bill["buffered"] = bill["sorted"] + bill["staged"]
    return bill


def meta(worker, real):
    prior = ps.meta(worker, real)
    prior["schema"] = "six-sweeps-1"
    prior["script"] = audit.digest(Path(__file__))
    prior["pins"] = PINS
    for name, digest in PINS.items():
        if audit.digest(ps.LEDGER.with_name("sweep-" + name + ".jsonl")) != digest:
            raise ValueError("changed PSO controls")
    return prior


def orders():
    for order in model.ORDERS:
        yield order
        if order in DERIVED:
            yield order + "-sweep"


def launch(args, name, folder, info):
    path = folder / "graph"
    if name in GENERATED:
        rows = sorted(set(example(name)))
        raw = folder / "rows"
        raw.write_bytes(tx.source(rows, "spo"))
    else:
        raw = campaign.physical(args.sources, name)
        if audit.digest(raw) != audit.PANELS[name][0]:
            raise ValueError("input changed")
        rows = list(tx.RECORD.iter_unpack(raw.read_bytes()))
    stats = profile(rows)
    caps = [max(1, x) for x in stats["dims"]]
    info.update(stats=stats, source=audit.digest(raw))
    calls = info["cases"]
    tx.invoke(calls, "build", args.worker, "native", raw, "-", path, *caps,
              *model.ceiling(*caps), feed=tx.source(rows, "pos"))
    info["image"] = audit.digest(path)
    size = path.stat().st_size
    for arm in orders():
        campaign.check_space(folder)
        vectors = model.reads(size, caps, "open" if arm.endswith("-sweep") else arm)
        try:
            data = tx.source(rows, arm[:3])
            tx.invoke(calls, arm, args.worker, "native-" + arm, path, *caps, vectors, "-", feed=data)
            del data
        except (OSError, ValueError) as error:
            calls.setdefault(arm, {})["error"] = tx.description(error)
    if audit.digest(path) != info["image"] or audit.digest(raw) != info["source"]:
        raise ValueError("changed input")

def run(args):
    header = meta(audit.digest(args.worker), bool(args.sources))
    with args.ledger.open("x") as out:
        def save(data):
            print(json.dumps(data, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), meta=header))
        for name in tx.REAL if args.sources else GENERATED:
            entry = dict(graph=name, cases={})
            try:
                campaign.check_space(args.ledger.parent)
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as folder:
                    launch(args, name, Path(folder), entry)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
                entry["error"] = tx.description(error)
            entry["rss"] = tx.memory()
            save(entry)
        if meta(audit.digest(args.worker), bool(args.sources)) != header:
            raise ValueError("worker changed")
        save(dict(finish=campaign.now()))


def records(path):
    _, *entries, _ = map(json.loads, path.read_text().splitlines())
    return {e["graph"]: e for e in entries}


def verify(entry, frozen, prior):
    graph = entry["graph"]
    cases = entry["cases"]
    info = entry["stats"]
    if list(cases) != ["build", *orders()] or not 0 < entry["rss"] < audit.RSS:
        raise ValueError("stages or driver peak")
    if graph in GENERATED:
        if profile(sorted(set(example(graph)))) != info:
            raise ValueError("synthetic profile")
    elif frozen is None or entry["source"] != audit.PANELS[graph][0]:
        raise ValueError("missing graph")
    for reference in [frozen, prior]:
        if reference is None:
            continue
        if reference["image"] != entry["image"] or reference["dims"] != info["dims"]:
            raise ValueError("image identity")
        for stage, historical in reference["cases"].items():
            if stage in cases and historical["bill"] != cases[stage]["bill"]:
                raise ValueError("prior action changed")
    n = info["dims"][0]
    caps = [max(1, x) for x in info["dims"]]
    size = cases["build"]["bill"]["bytes"]
    vectors = model.reads(size, caps, "open")
    opening = cases["spo"]["bill"]["check_reads"]
    w = (n + 63) // 64
    for arm, receipt in cases.items():
        if receipt["status"] or not 0 < receipt["rss"] < audit.RSS:
            raise ValueError("status or worker peak")
        if arm != "build":
            model.expect(receipt["bill"], rows=n, verified=1, distinct=n, check_reads=opening,
                         open_vectors=vectors, labels=info["labels"])
    base = sum(cases[o]["bill"]["reads"] for o in model.ORDERS)
    current = base
    traffic = 0
    for order in DERIVED:
        a = cases[order]["bill"]
        b = cases[order + "-sweep"]["bill"]
        model.expect(b, **expected(info, order), sweep_vectors=vectors)
        if b["bitmap_keys"] >= 128 or b["scratch"] > 8 * w:
            raise ValueError("workspace or group bound")
        tested = info["labels"] if order == "sop" else w
        cleared = (tested + 63) // 64 if order == "sop" else w
        probes = b["bitmap_keys"] * tested
        lo = b["bitmap_rows"] + probes
        st = b["bitmap_rows"] + b["bitmap_keys"] * cleared + b["scratch"] // 8 + b["staged"]
        if b["loads"] < lo or b["stores"] < st:
            raise ValueError("scratch undercount")
        if not b["heap_keys"]:
            model.expect(b, loads=lo, stores=st, comparisons=0)
        delta = b["reads"] - a["reads"]
        temp = 8 * (b["loads"] + b["stores"])
        price = "never" if delta >= 0 else (str(Fraction(-delta, temp)) if temp else "always")
        print(graph, order, n, size, opening, vectors, a[order + "_vectors"] - vectors,
              b["scratch"], b["bitmap_keys"], probes, b["comparisons"], a["reads"],
              b["reads"], delta, temp, price, delta + temp, cases[order + "-sweep"]["rss"])
        current += delta
        traffic += temp
    return graph, base, current, traffic, current + traffic - base


def inspect(path):
    header, *body, end = map(json.loads, path.read_text().splitlines())
    info = header["meta"]
    if meta(info["worker"], info["real"]) != info or not end["finish"]:
        raise ValueError("lineage")
    panel = "training" if info["real"] else "generated"
    earlier = records(ps.LEDGER.with_name("sweep-" + panel + ".jsonl"))
    original = records(ps.LEDGER) if info["real"] else {}
    failed = 0
    totals = []
    print("graph order n image opening vectors saved scratch heavy tests cmp prior sweep delta touches price unit_delta rss")
    for name, entry in zip(tx.REAL if info["real"] else GENERATED, body, strict=True):
        if entry["graph"] != name:
            raise ValueError("graph order")
        if "error" in entry or any("error" in x for x in entry["cases"].values()):
            failed += 1
            print(name, "failure", entry.get("error", "call"))
            continue
        totals.append(verify(entry, earlier.get(name), original.get(name)))
    print("graph prior_all current_all sweep_scratch conservative_delta")
    for item in totals:
        print(*item)
    print("graphs", len(body), "failed", failed)
    if failed:
        raise ValueError("registered panel had failures")


def smoke(worker):
    rows = [(i % 11, model.HIGH - i % 7, i * 257) for i in range(477)]
    info = profile(rows)
    dims = info["dims"]
    with tempfile.TemporaryDirectory() as folder:
        spo = Path(folder) / "spo"
        spo.write_bytes(tx.source(rows, "spo"))
        image = Path(folder) / "image"
        built = model.run(worker, "native", spo, "-", image, *dims, *model.ceiling(*dims),
                          feed=tx.source(rows, "pos"))
        budget = built["open_vectors"]
        for order in DERIVED:
            feed = tx.source(rows, order)
            head = [worker, "native-" + order + "-sweep", image, *dims]
            model.run(*head, budget - 1, "-", feed=b"", failure="insufficient read allowance")
            model.run(*head, budget, "-", feed=feed[:-1], failure="UnexpectedEof")
            result = model.run(*head, budget, "-", feed=feed)
            model.expect(result, **expected(info, order), distinct=len(rows), verified=1)
            canonical = model.run(worker, order + "-sweep", image, *dims, budget, "-",
                                  feed=model.data(rows, order, False))
            if result != canonical:
                raise ValueError("native and canonical fields differ")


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
