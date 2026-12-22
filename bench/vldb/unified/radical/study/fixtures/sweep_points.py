"""Meter a single PSO sweep against the frozen subject merge, including failures."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import tempfile

import transfer_points as tx
from transfer_points import audit, campaign, model


HERE = Path(__file__).resolve().parent
LEDGER = tx.BASE.with_name("point-transfer.jsonl")
DIGEST = "05e0a94a3f3f17a637f91a9026eff842540464154e08542abac252eac82763b0"
GENERATED = ("empty", "one", "flat", "alternating", "narrow", "dense", "giant", "partial", "wide")
ARMS = ("pso", "pso-sweep")


def example(name):
    high = 2**64 - 1
    n = 127 * 128
    if name == "empty":
        return []
    if name == "wide":
        rows = [(i * 7919, (0, 1 << 63, high)[i % 3], i * 53) for i in range(320)]
        return rows + [(high, 0, high)]
    if name == "one":
        return [(i // 3, high, n - i) for i in range(n)]
    if name == "flat":
        return [(i, i % 47, high) for i in range(n)]
    if name == "alternating":
        return [(high - i, i % 5, i % (1, 17, 256, 3, 4096)[i % 5]) for i in range(n)]
    if name in ("dense", "narrow"):
        step = 128 if name == "dense" else 127
        return [(n - i, i // step, i % step) for i in range(n)]
    if name == "giant":
        return [(0, i % 2, i) for i in range(n)]
    if name == "partial":
        return [(i, i % 7, i % 2 if i % 7 < 5 else i) for i in range(193)]
    raise ValueError("unknown graph")


def profile(rows):
    degree = Counter()
    labels = defaultdict(set)
    subjects = set()
    for s, p, o in rows:
        degree[p] += 1
        labels[p].add(o)
        subjects.add(s)
    hist = Counter((len(labels[p]), degree[p]) for p in degree)
    return [len(rows), len(subjects), len(degree)], [[d, n, k] for (d, n), k in sorted(hist.items())]


def shape(dims, groups):
    n, s, p = dims
    w = (n + 63) // 64
    k = w // 2
    d = sum(size * count for size, _, count in groups)
    result = dict(
        scratch=8 * min(w, 2 * d), staged=0, peak_runs=0, local_rows=0,
        inline_keys=0, inline_rows=0, heap_keys=0, heap_rows=0, bitmap_keys=0, bitmap_rows=0,
    )
    if n != sum(edges * count for _, edges, count in groups) or p != sum(item[2] for item in groups):
        raise ValueError("profile")
    if p == 1 and d > 1:
        result.update(scratch=0, local_rows=n)
    else:
        for size, edges, count in groups:
            name = "inline" if size == 1 else "heap" if size <= k else "bitmap"
            result[name + "_keys"] += count
            result[name + "_rows"] += count * edges
            result["staged"] += count * min(size, k)
            result["peak_runs"] = max(result["peak_runs"], min(size, k))
    result["sorted"] = result["heap_rows"] + result["bitmap_rows"]
    result["buffered"] = result["sorted"] + result["staged"]
    return result


def launch(args, name, folder, info):
    path = folder / "image"
    if name in GENERATED:
        rows = sorted(set(example(name)))
        raw = folder / "rows"
        raw.write_bytes(tx.source(rows, "spo"))
    else:
        raw = campaign.physical(args.sources, name)
        if audit.digest(raw) != audit.PANELS[name][0]:
            raise ValueError("wrong input hash")
        rows = list(tx.RECORD.iter_unpack(raw.read_bytes()))
    dims, groups = profile(rows)
    caps = [max(1, x) for x in dims]
    info.update(dims=dims, groups=groups, source=audit.digest(raw))
    calls = info["cases"]
    tx.invoke(calls, "build", args.worker, "native", raw, "-", path, *caps,
              *model.ceiling(*caps), feed=tx.source(rows, "pos"))
    info["image"] = audit.digest(path)
    size = path.stat().st_size
    data = tx.source(rows, "pso")
    for arm in ARMS:
        campaign.check_space(folder)
        vectors = model.reads(size, caps, "open" if arm == ARMS[1] else "pso")
        try:
            tx.invoke(calls, arm, args.worker, "native-" + arm, path, *caps, vectors, "-", feed=data)
        except (OSError, ValueError) as error:
            calls.setdefault(arm, {})["error"] = tx.description(error)
    if audit.digest(path) != info["image"] or audit.digest(raw) != info["source"]:
        raise ValueError("changed input")


def meta(worker, real):
    if audit.digest(LEDGER) != DIGEST:
        raise ValueError("different control")
    base = tx.meta(worker, "frozen")
    base["basis"] = base.pop("pin")
    del base["oracle"]
    base["schema"] = "slot-sweep-1"
    base["transfer"] = DIGEST
    base["sweep"] = audit.digest(Path(__file__))
    base["real"] = real
    return base


def run(args):
    header = meta(audit.digest(args.worker), bool(args.sources))
    with args.ledger.open("x") as out:
        def save(record):
            print(json.dumps(record, separators=(",", ":")), file=out, flush=True)

        save(dict(meta=header, start=campaign.now()))
        for graph in tx.REAL if args.sources else GENERATED:
            record = dict(graph=graph, cases={})
            try:
                campaign.check_space(args.ledger.parent)
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as folder:
                    launch(args, graph, Path(folder), record)
            except (OSError, ValueError, TypeError, IndexError, KeyError) as error:
                record["error"] = tx.description(error)
            record["rss"] = tx.memory()
            save(record)
        if header != meta(audit.digest(args.worker), bool(args.sources)):
            raise ValueError("changed worker")
        save(dict(finish=campaign.now()))

def verify(row, prior):
    name = row["graph"]
    dims = row["dims"]
    caps = [max(1, x) for x in dims]
    n, s, _ = dims
    w = (n + 63) // 64
    cases = row["cases"]
    if list(cases) != ["build", *ARMS] or not 0 < row["rss"] < audit.RSS:
        raise ValueError("incomplete stages")
    for stage in cases.values():
        if stage["status"] or not 0 < stage["rss"] < audit.RSS:
            raise ValueError("bad status or RSS")
    a, b = [cases[arm]["bill"] for arm in ARMS]
    size = cases["build"]["bill"]["bytes"]
    for scan in (a, b):
        model.expect(scan, verified=1, distinct=n, bytes=size, rows=n, subjects=s,
                     check_reads=a["check_reads"], pso_vectors=model.reads(size, caps, "pso"))
    if prior:
        if row["image"] != prior["image"] or row["source"] != audit.PANELS[name][0]:
            raise ValueError("input or image changed")
        if dims != prior["dims"] or a != prior["cases"]["pso"]["bill"]:
            raise ValueError("subject merge changed")
    elif (dims, row["groups"]) != profile(sorted(set(example(name)))):
        raise ValueError("synthetic profile")
    expected = shape(dims, row["groups"])
    model.expect(b, sweep_vectors=model.reads(size, caps, "open"), **expected)
    loads = b["bitmap_rows"] + w * b["bitmap_keys"]
    stores = loads + b["staged"] + b["scratch"] // 8
    if b["bitmap_keys"] >= 128 or b["loads"] < loads or b["stores"] < stores:
        raise ValueError("workspace traffic")
    if b["heap_rows"] == 0:
        model.expect(b, comparisons=0, loads=loads, stores=stores)
    elif not 0 < b["comparisons"] <= 2 * b["heap_rows"] * (1 + b["peak_runs"].bit_length()):
        raise ValueError("heap comparisons")
    delta = a["reads"] - b["reads"]
    scratch = 8 * (b["loads"] + b["stores"])
    price = "never" if delta <= 0 else (str(Fraction(delta, scratch)) if scratch else "always")
    print(name, n, 16*s, b["scratch"], a["pso_vectors"] - b["sweep_vectors"],
          b["inline_rows"], b["local_rows"], b["heap_rows"], b["bitmap_rows"],
          a["reads"], b["reads"], b["comparisons"], 8*b["loads"], 8*b["stores"], b["check_reads"], b["sweep_vectors"], price, scratch-delta)


def inspect(ledger):
    header, *rows, end = map(json.loads, ledger.read_text().splitlines())
    info = header["meta"]
    if info != meta(info["worker"], info["real"]) or not end["finish"]:
        raise ValueError("lineage")
    controls = {}
    if info["real"]:
        _, *events, _ = map(json.loads, LEDGER.read_text().splitlines())
        controls = {e["graph"]: e for e in events}
    failed = 0
    print("graph rows subject_bytes scratch saved inline local merged marked subject_reads sweep_reads cmp scratch_read_B scratch_write_B open_reads open_vectors strict_price ceiling_delta")
    for name, row in zip(tx.REAL if controls else GENERATED, rows, strict=True):
        if row["graph"] != name:
            raise ValueError("graph order")
        if "error" in row or any("error" in event for event in row["cases"].values()):
            failed += 1
            print(name, "failure", row.get("error", "stage"))
            continue
        verify(row, controls.get(name))
    print("graphs", len(rows), "failed", failed)
    if failed:
        raise ValueError("registered sweep failures")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger", type=Path)
    cli.add_argument("--worker", type=Path)
    cli.add_argument("--sources", type=Path)
    args = cli.parse_args()
    if args.worker:
        run(args)
    elif args.sources:
        cli.error("--sources requires --worker")
    inspect(args.ledger)


if __name__ == "__main__":
    main()
