#!/usr/bin/env python3
"""Reproduce implicit reachability COUNT diagnostics on private deterministic disk bases."""
import argparse
from collections import Counter
from functools import cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import contact_shapes
import contact_rank_shapes
import contact_mask_shapes
import contact_rent_shapes
import contact_admission_shapes

# Run from the repository root. Both worker surfaces use the WDBench
# supervision, timeout, complete-body and typed bag checks.
sys.path.insert(0, str(Path("bench/vldb/wdbench").resolve()))
from run import check_body
from worker import session

FILES = {"ids": "wdbench-ids", "http": "triplelight"}
QUERY = (b"SELECT (COUNT(*) AS ?count) WHERE { ?s <urn:k> <urn:A> . ?s <urn:owner> ?u . "
         b"?t <urn:k> <urn:B> . ?t <urn:tag> ?v . ?s <urn:edge>+ ?t . }")
TYPES = "http://www.w3.org/2001/XMLSchema#integer"
CASES = {
    "tall": ("hub", 31, 4),
    "wide": ("hub", 4, 31),
    "square": ("hub", 127, 127),
    "empty": ("empty", 127, 127),
    "mixed": ("mixed", 7, 1),
    "one-row": ("gap", 127, 127),
    "one-cell": ("diagonal", 127, 127),
    "trap": ("trap", 102, 1),
    "outlier": ("outlier", 127, 127),
    "detour": ("detour", 127, 127),
    "long": ("hub", 32768, 4),
    "billion": ("hub", 32768, 32768),
    "billion-row": ("gap", 32768, 32768),
    "billion-cell": ("diagonal", 32768, 32768),
    "billion-outlier": ("outlier", 32768, 32768),
    "billion-detour": ("detour", 32768, 32768),
}
# Additional memory-pressure controls use the same query, physical
# generator and scalar verifier. The original 760-attempt panel is fixed.
SHAPES = {**CASES,
          "cap-row": ("gap", 1200, 1200),
          "cap-runs": ("runs", 1200, 1200),
          "billion-runs": ("runs", 32768, 32768)}
ALL = {**SHAPES, **contact_shapes.EXTRA}
DYNAMIC = {**ALL, **contact_shapes.DYNAMIC}
REGISTERED = {**DYNAMIC, **contact_rank_shapes.CASES, **contact_mask_shapes.EXTRA, **contact_rent_shapes.EXTRA,
              **contact_admission_shapes.EXTRA}
SUCCESSORS = ("contact-frontier", "contact-pivot")
RANKED = ("contact-double", "contact-prefix", "contact-universal", "contact-dense", "contact-runs", "contact-bits")
MASKED = ("contact-cache", "contact-branch", "contact-fold", "contact-switch")
ADAPTIVE = ("contact-forecast", "contact-rent")
HISTORY = ("contact-paid", "contact-replay", "contact-full", "contact-restore", "contact-recover")
COMPACT = ("contact-sorted", "contact-window", "contact-compact")
RESIDENT = ("contact-reclaim", "contact-stream", "contact-trim", "contact-saturate")
SUFFIX = ("contact-points", "contact-labels", "contact-mixed")
INDEXED = (*SUCCESSORS, *RANKED, *MASKED, *ADAPTIVE, *HISTORY, *COMPACT, *RESIDENT, *SUFFIX, "contact-park", "contact-thread", "contact-wide")
LAYOUTS = ("v5", "v6", "v5-shared", "v6-shared")
CONTACT = ("contact", "contact-live", "contact-groups")
BASE = ("cells", "cover", "hub", "matching")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checksum(blob):
    return hashlib.sha256(blob).hexdigest()


def weights(name):
    kind, n, m = REGISTERED[name]
    left = [1 + i % 3 for i in range(n)]
    right = [1 + j % 5 for j in range(m)]
    if name in contact_admission_shapes.EXTRA:
        return [1] * n, [1] * m
    if kind == "anchor":
        left[-1] = 3
    elif kind == "diagonal":
        left, right = [2] * n, [3] * m
    elif kind == "blocks":
        left = [1 + i % 5 for i in range(n)]
        right = [1 + i % 7 for i in range(m)]
    elif kind in ("outlier", "detour", "runs", "lag", "bridge", "private", "forest", "split", "barrier", "ranked", "mask", "overflow"):
        left, right = [1] * n, [1] * m
    return left, right


def expected(name):
    """Closed forms from the reachability relation of each generator."""
    left, right = weights(name)
    kind = REGISTERED[name][0]
    if name in contact_admission_shapes.EXTRA:
        return contact_admission_shapes.expected(kind, len(left))
    if name in contact_rent_shapes.EXTRA:
        return contact_rent_shapes.expected(kind, left, right)
    if kind == "forest":
        return 0
    if kind == "blocks":
        return 7753
    if kind == "runs":
        return len(left) * (len(right) - 7)
    if kind == "diagonal":
        return sum(left) * sum(right) - left[0] * right[0]
    if kind in ("gap", "empty", "trap"):
        left = left[:-1]
    elif kind == "mixed":
        left = [left[3]]
    return sum(left) * sum(right)


def graph(name):
    kind, n, m = REGISTERED[name]
    left, right = weights(name)
    if name in contact_admission_shapes.EXTRA:
        yield from contact_admission_shapes.graph(kind, n)
        return
    if name in contact_rent_shapes.EXTRA:
        for s, t in contact_rent_shapes.before(kind, m):
            yield f"<urn:{s}> <urn:edge> <urn:{t}> ."
    if kind == "barrier":
        for s, t in contact_shapes.edges(kind, n):
            yield f"<urn:{s}> <urn:edge> <urn:{t}> ."
    if kind == "outlier":
        # Introduce h before the outlier so each reverse list sees it
        # first under either lexical or insertion-ordered interning.
        for j in range(m):
            yield f"<urn:h> <urn:edge> <urn:t{j:05}> ."
    for tag, axis, side, leaf in (("s", left, "A", "owner"), ("t", right, "B", "tag")):
        for i, weight in enumerate(axis):
            key = "h" if kind == "diagonal" and i == 0 else f"{tag}{i:05}"
            yield f"<urn:{key}> <urn:k> <urn:{side}> ."
            for j in range(weight):
                yield f"<urn:{key}> <urn:{leaf}> <urn:{leaf}{j}> ."
    if kind == "barrier":
        return
    if name in contact_rent_shapes.EXTRA:
        for s, t in contact_rent_shapes.edges(kind, m):
            yield f"<urn:{s}> <urn:edge> <urn:{t}> ."
        return
    if name in contact_mask_shapes.EXTRA:
        for s, t in contact_mask_shapes.edges(name):
            yield f"<urn:{s}> <urn:edge> <urn:{t}> ."
        return
    if kind == "ranked":
        for s, t in contact_rank_shapes.edges(name):
            yield f"<urn:{s}> <urn:edge> <urn:{t}> ."
        return
    if name in contact_shapes.EXTRA or kind == "split":
        for s, t in contact_shapes.edges(kind, n):
            yield f"<urn:{s}> <urn:edge> <urn:{t}> ."
        return
    for i in range(n):
        if kind == "diagonal" and i == 0 or kind == "mixed" and i != 3:
            continue
        if i == n - 1 and kind == "outlier":
            for j in range(m):
                yield f"<urn:s{i:05}> <urn:edge> <urn:t{j:05}> ."
            return
        if i == n - 1 and kind == "detour":
            yield f"<urn:s{i:05}> <urn:edge> <urn:x00000> ."
            yield "<urn:x00000> <urn:edge> <urn:h> ."
            continue
        if i == n - 1 and kind in ("gap", "trap", "empty"):
            if kind != "empty":
                yield f"<urn:s{i:05}> <urn:edge> <urn:x00000> ."
            if kind == "trap":
                for j in range(n):
                    yield f"<urn:x{j:05}> <urn:edge> <urn:x{j + 1:05}> ."
            continue
        yield f"<urn:s{i:05}> <urn:edge> <urn:h> ."
    for j in range(int(kind == "diagonal"), m):
        label = f"x{j:05}" if kind == "runs" and j and j % (m // 8) == 0 else "h"
        yield f"<urn:{label}> <urn:edge> <urn:t{j:05}> ."


def payload(name):
    return ("\n".join(graph(name)) + "\n").encode("ascii")


@cache
def graph_facts(name):
    blob = payload(name)
    left, right = weights(name)
    return checksum(blob), blob.count(b"\n"), sum(left) * sum(right), expected(name)


def layouts(name):
    return LAYOUTS if name == "billion-cell" else ("v6-shared",)


def panels(name):
    if name == "billion-cell":
        arms = ["contact-groups"]
        frames = ("control", "carry", "project-carry")
    elif name in ("billion-row", "billion-outlier", "billion-detour"):
        arms, frames = ["contact-groups"], ("control",)
    elif name in ("long", "billion"):
        arms, frames = ["hub", "matching", *CONTACT], ("control",)
    else:
        arms, frames = [*BASE, *CONTACT], ("control",)
    for arm in arms:
        for frame in frames:
            for sweep in ("row", "column"):
                yield arm, frame, sweep


def build(root, binary, name, layout):
    base = root / f"{name}-{layout}"
    base.mkdir()
    data = payload(name)
    source = base / "graph.nt"
    source.write_bytes(data)
    store = base / "store"
    env = dict(os.environ, TL_ADAPTIVE="all" if layout.startswith("v6") else "off",
               TL_SHARED_POS="share" if layout.endswith("shared") else "off")
    with (base / "build.log").open("xb") as out:
        for args in (["build-disk", source, store, "--build-external"], ["verify", store]):
            subprocess.run([binary, *args], env=env, check=True, timeout=120, stdout=out, stderr=out)
    return dict(name=name, layout=layout, graph_sha256=checksum(data), triples=data.count(b"\n"),
                manifest_sha256=checksum((store / "MANIFEST").read_bytes()),
                bytes=sum(p.stat().st_size for p in store.rglob("*") if p.is_file()))


def worker_args(store, triples, arm, frame, sweep):
    if arm in CONTACT or arm in INDEXED or arm in ("cells", "contact-retire"):
        strategy = "meeting"
    elif arm == "cover":
        strategy = "cover"
    elif arm in ("hub", "matching"):
        strategy = "paired"
    else:
        raise ValueError(f"unknown contact control {arm}")
    return argparse.Namespace(
        store=store, expected_triples=triples, crj=strategy, frame=frame, frame_order=True,
        sweep=sweep, factor="cells" if arm == "cover" else arm,
        timeout=15, grace=3, startup_timeout=60, max_bytes=1 << 16, max_rows=8,
        memory_mb=128, cache_mb=32,
    )


def answer(sample, body):
    if body is None:
        return sample
    sample.update(check_body(body, {"count"}, 8, sample.get("id_rows")))
    if sample["status"] == "ok":
        values = json.loads(body)["results"]["bindings"]
        if len(values) == 1 and set(values[0]) == {"count"}:
            sample["cell"] = values[0]["count"]
        else:
            sample["status"] = "invalid_answer"
    return sample


def run_one(directory, binary, mode, args):
    paths = {}
    for field, tag in [("dispatch_path", "dispatch"), ("factor_path", "factors"), ("repr_log", "plans")]:
        path = directory.with_suffix("." + tag)
        setattr(args, field, path)
        paths[tag] = path.open("x+b")
    try:
        with session(mode, binary, args) as worker:
            for i in range(2):
                sample = answer(*worker.ask(QUERY))
                for tag, f in paths.items():
                    sample[tag] = [json.loads(line) for line in f]
                yield dict(repetition=i, **sample)
    finally:
        for f in paths.values():
            f.close()


def fresh_env():
    for key in list(os.environ):
        if key.startswith(("TL_", "TRIPLELIGHT_")):
            del os.environ[key]
    os.environ["RAYON_NUM_THREADS"] = "1"


def capture(args):
    fresh_env()
    root = args.private.resolve()
    root.mkdir(mode=0o700)
    binaries = {mode: args.release.resolve() / f for mode, f in FILES.items()}
    meta = dict(v=1, source=(args.release / "revision").read_text().strip(),
                tree=(args.release / "tree").read_text().strip(),
                compiler=(args.release / "toolchain").read_text().strip(),
                binaries={mode: checksum(f.read_bytes()) for mode, f in binaries.items()},
                query_sha256=checksum(QUERY), machine=platform.machine(), os=platform.system())
    (root / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
    with (root / "stores.jsonl").open("x") as stores, (root / "raw.jsonl").open("x") as log:
        for name in args.cases or CASES:
            for layout in layouts(name):
                data = build(root, binaries["http"], name, layout)
                print(json.dumps(data, sort_keys=True), file=stores, flush=True)
                base = root / f"{name}-{layout}"
                for arm, frame, sweep in panels(name):
                    for mode, binary in binaries.items():
                        flags = worker_args(base / "store", data["triples"], arm, frame, sweep)
                        directory = base / "-".join((arm, frame, sweep, mode))
                        for row in run_one(directory, binary, mode, flags):
                            row.update(name=name, layout=layout, mode=mode, arm=arm, frame=frame, sweep=sweep)
                            print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=log, flush=True)
                            if row["status"] != "ok":
                                print("failure", name, arm, frame, mode, sweep, row["status"], flush=True)
                print("done", name, layout, flush=True)


def packed(private):
    def lines(name):
        return [json.loads(s) for s in (private / name).read_bytes().splitlines()]
    return dict(meta=json.loads((private / "meta.json").read_bytes()),
                stores=lines("stores.jsonl"), rows=lines("raw.jsonl"))


def shape_bounds(name):
    """Exact meeting optima in the one-event-per-step private cursor model."""
    kind, n, m = REGISTERED[name]
    if name in contact_admission_shapes.EXTRA:
        return contact_admission_shapes.optimum(kind, n)
    if name in contact_rent_shapes.EXTRA:
        return contact_rent_shapes.optimum(kind, m)
    if kind in ("hub", "empty"):
        return n + m
    if kind == "diagonal":
        return 4 * n - 3
    if kind in ("gap", "detour"):
        return 2 * n + 2
    if kind == "outlier":
        return 3 * n - 1
    if kind == "runs":
        return 2 * n + 14
    if kind == "mixed":
        return 5
    if kind == "trap":
        return 2 * n + 1
    if kind in ("mask", "overflow"):
        return (6 if kind == "mask" else 38) * n
    if kind == "ranked":
        return contact_rank_shapes.optimum(name)
    return contact_shapes.optimum(kind, n)


def check_contact(row, batch, factors, allow_decline=False):
    name, arm = row["name"], row["arm"]
    kind, n, m = REGISTERED[name]
    events = batch["events"]
    pairs = batch["pairs"]
    bulk = batch["contact_bulk"]
    expected_policy = {"contact": "sample", "contact-live": "live",
                       "contact-groups": "groups", "contact-retire": "retire",
                       **{k: k.removeprefix("contact-") for k in INDEXED}}
    require(batch["contact_policy"] == expected_policy[arm], "wrong contact policy")
    require(batch["contact"] == ("certified" if pairs == 0 else "meeting"), "wrong continuation")
    require(batch["contact_matched"] == min(n, m), "wrong matching size")
    require(batch["contact_transposed"] == ((n < m) if row["sweep"] == "row" else (m < n)),
            "wrong pivot orientation")
    require(factors["bulk"] == bulk and factors["scanned"] == pairs and bulk + pairs == n * m,
            "first contacts did not partition the product")
    require(batch["contact_redeemed"] <= batch["contact_reserved"] <= batch["contact_probes"]
            <= abs(n - m), "reservation count outside range")
    require(events + batch["contact_reserved"] + batch["contact_redeemed"] == 2 * batch["rounds"],
            "unbalanced reservations")
    require(batch["contact_edges"] <= batch["contact_events"] <= events
            and batch["contact_edges"] <= batch["edges"] <= events, "speculation outside total")
    require(batch["seeks"] + batch["frame_advances"] == events, "cursor work mismatch")
    declined = batch["contact_index_declined"]
    require(declined is False or (declined is True and allow_decline and arm == "contact-groups"
                                  and pairs == n * m), "exception index charge failed")
    grouped = arm in ("contact-groups", "contact-retire", *INDEXED) and not declined
    require(bool(batch["contact_index_bytes"]) == (grouped and pairs > 0),
            "unexpected partition allocation")
    require((sum(batch["contact_" + f] for f in ("direct", "meet", "single")) ==
             batch["contact_included"] * batch["contact_live_columns"]), "incidence overlap")
    if kind == "hub":
        require(events == n + m and pairs == 0, "common hub missed")
    if kind in ("gap", "detour"):
        require(events == 2 * n + 4, "single negative row replay changed")
    if kind == "diagonal":
        require(events == 6 * n - 4, "negative diagonal replay changed")
    if kind == "outlier":
        require(events == 4 * n - 2, "outlier cursor ordering changed")
    if kind == "runs":
        require(events == 2 * n + 28, "interleaved reverse exhaustion changed")
    if kind in ("gap", "detour", "diagonal", "outlier", "runs"):
        exceptions = {"gap": n, "detour": n, "diagonal": 1, "outlier": n - 1, "runs": 7 * n}[kind]
        if arm in ("contact-retire", *INDEXED) and kind in ("gap", "runs"):
            exceptions = 1 if kind == "gap" else 7
        if arm in INDEXED:
            require(pairs <= exceptions, "more visits than static retirement")
        else:
            require(pairs == (exceptions if grouped else n * m), "wrong exception count")
    bound = shape_bounds(name)
    require(bound <= events <= 2 * bound, "outside the private-event bounds")


def identity(row):
    return tuple(row[k] for k in ("name", "layout", "arm", "frame", "sweep", "mode", "repetition"))


def reference_cell(name):
    return {"type": "literal", "datatype": TYPES, "value": str(expected(name))}


def reference_bag(name):
    data = {"head": {"vars": ["count"]}, "results": {"bindings": [{"count": reference_cell(name)}]}}
    return list(check_body(json.dumps(data).encode(), {"count"}, 1, 1)["typed"])


def check_answer(row, references, seen, memory_mb=128, allow_decline=False):
    name, _, arm, _, sweep, mode, _ = identity(row)
    require((row["typed"], row.get("cell")) == references[name], "typed answer mismatch")
    require(row["wall_ns"] >= row[f"{mode}_ns"] >= 0 and row["start"] == 1, "invalid clock")
    require(len(row["dispatch"]) == len(row["factors"]) == 1, "incomplete receipt")
    plans = [p for p in row["plans"] if p["shape"] == "rectangle"]
    require(len(plans) == 1 and plans[0]["outcome"] == "Accepted", "representation declined")
    log, factors = row["dispatch"][0], row["factors"][0]
    total, answer = graph_facts(name)[2:]
    roots = list(REGISTERED[name][1:])
    if sweep == "column":
        roots.reverse()
    # First-exterior Hub replaces paired mode on the first real
    # pivot, including when the opening policy is matching-first.
    strategy = "hub" if arm in ("hub", "matching") else "cover" if arm == "cover" else "meeting"
    require(log["strategy"] == strategy
            and log["plus"] and log["predicate_known"] and log["inverse"] == (sweep == "column")
            and log["reason"] == "eligible" and not log["fallback"], "inactive plan")
    require(log["rows"] == total and factors["count"] == answer
            and [factors["sources"], factors["targets"]] == roots, "wrong bag")
    require(plans[0]["operator"] == ("RowFirst" if sweep == "row" else "ColumnFirst")
            and plans[0]["reason"] == "Forced", "wrong sweep")
    require(log["events"] >= shape_bounds(name), "fewer events than the meeting optimum")
    require(log["factor_bytes"] <= log["peak_bytes"] <= memory_mb << 20, "query cap exceeded")
    if arm in CONTACT or arm in INDEXED or arm == "contact-retire":
        check_contact(row, log, factors, allow_decline)
    key = name, arm, sweep, log.get("contact_index_declined", False)
    work = (log["events"], log["edges"], log["rounds"], log["pairs"], log["demand_sha256"], factors)
    require(seen.setdefault(key, work) == work, "layout, frame, surface or replay changed logical work")


def validate(data, cases=CASES):
    require(data["meta"]["query_sha256"] == checksum(QUERY), "query changed")
    require(set(data["meta"]["binaries"]) == set(FILES), "missing surface")
    expected_stores = [(name, layout) for name in cases for layout in layouts(name)]
    stores = data["stores"]
    require([(s["name"], s["layout"]) for s in stores] == expected_stores, "store set changed")
    for s in stores:
        require((s["graph_sha256"], s["triples"]) == graph_facts(s["name"])[:2], "graph changed")
        require(s["bytes"] > 0 and len(s["manifest_sha256"]) == 64, "missing storage details")
    expected_rows = [(name, layout, *arm, mode, i) for name, layout in expected_stores
                     for arm in panels(name) for mode in FILES for i in range(2)]
    rows = data["rows"]
    require(list(map(identity, rows)) == expected_rows, "attempt set or order changed")
    references = {name: (reference_bag(name), reference_cell(name)) for name in cases}
    seen = {}
    statuses = Counter()
    for row in rows:
        statuses[row["status"]] += 1
        if row["status"] != "ok":
            continue
        check_answer(row, references, seen)
    return dict(attempts=len(rows), statuses=dict(statuses), comparisons=len(seen))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    take = commands.add_parser("capture")
    take.add_argument("release", type=Path)
    take.add_argument("private", type=Path)
    take.add_argument("--cases", nargs="+", choices=CASES)
    pack = commands.add_parser("pack")
    pack.add_argument("private", type=Path)
    pack.add_argument("ledger", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("ledger", type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
        data = packed(args.private)
        print(json.dumps(validate(data, args.cases or CASES), sort_keys=True))
    elif args.action == "pack":
        data = packed(args.private)
        raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        with args.ledger.open("xb") as out:
            out.write(gzip.compress(raw, mtime=0))
        print(json.dumps(validate(data), sort_keys=True))
    else:
        print(json.dumps(validate(json.loads(gzip.decompress(args.ledger.read_bytes()))), sort_keys=True))


if __name__ == "__main__":
    main()
