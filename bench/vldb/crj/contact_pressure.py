#!/usr/bin/env python3
"""Compare contact index revisions on identical V6 shared stores at two memory caps."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import platform

import contact_demo as demo
from contact_demo import require
from contact_report import SOURCE, TREE

SOURCES = {
    "links": (SOURCE, TREE),
    "ranges": ("8bfd6a8ee368277f509eab559982a68c02105845", "5bad5b81ccdb3207fce5e7a889bb6f9335e2548e"),
}
LAYOUT = "v6-shared"
POLICY = "contact-groups"
DEADLINE = 2


def panels(name):
    frames = ("control", "project-carry") if name == "billion-cell" else ("control",)
    low = 24 if max(demo.SHAPES[name][1:]) == 32768 else 1
    for f, frame in enumerate(frames):
        for s, sweep in enumerate(("row", "column")):
            for m, mode in enumerate(demo.FILES):
                for c, cap in enumerate((128, low)):
                    versions = list(SOURCES)
                    if (f + s + m + c) % 2:
                        versions.reverse()
                    for version in versions:
                        yield frame, sweep, mode, cap, version


def provenance(release):
    return {
        "source": (release / "revision").read_text().strip(),
        "tree": (release / "tree").read_text().strip(),
        "compiler": (release / "toolchain").read_text().strip(),
        "binaries": {k: demo.checksum((release / exe).read_bytes()) for k, exe in demo.FILES.items()},
    }


def check_meta(meta):
    require(meta["query_sha256"] == demo.checksum(demo.QUERY) and meta["timeout_s"] == DEADLINE,
            "wrong query or deadline")
    require(set(meta["workers"]) == set(SOURCES), "wrong builds")
    for version, expected in SOURCES.items():
        build = meta["workers"][version]
        require((build["source"], build["tree"]) == expected, "wrong build revision")
        require(set(build["binaries"]) == set(demo.FILES) and
                all(len(v) == 64 for v in build["binaries"].values()), "missing binary hash")
    require(len({b["compiler"] for b in meta["workers"].values()}) == 1, "different compilers")


def capture(args):
    demo.fresh_env()
    paths = {k: getattr(args, k).resolve() for k in SOURCES}
    root = args.private.resolve()
    meta = dict(workers={v: provenance(p) for v, p in paths.items()},
                machine=platform.machine(), os=platform.system(), query_sha256=demo.checksum(demo.QUERY),
                timeout_s=DEADLINE)
    check_meta(meta)
    root.mkdir(mode=0o700)
    (root / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
    writer = paths["links"] / demo.FILES["http"]
    with (root / "stores.jsonl").open("x") as stores, (root / "raw.jsonl").open("x") as log:
        for name in args.cases or demo.SHAPES:
            base = root / f"{name}-{LAYOUT}"
            store = demo.build(root, writer, name, LAYOUT)
            print(json.dumps(store, sort_keys=True), file=stores, flush=True)
            for frame, sweep, mode, cap, version in panels(name):
                binary = paths[version] / demo.FILES[mode]
                flags = demo.worker_args(base / "store", store["triples"], POLICY, frame, sweep)
                flags.memory_mb = cap
                flags.timeout = DEADLINE
                prefix = base / "-".join((frame, sweep, mode, str(cap), version))
                for row in demo.run_one(prefix, binary, mode, flags):
                    row.update(name=name, layout=LAYOUT, arm=POLICY, frame=frame, sweep=sweep,
                               mode=mode, memory_mb=cap, version=version)
                    print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=log, flush=True)
                    if row["status"] != "ok":
                        print("failure", name, frame, sweep, mode, cap, version, row["status"], flush=True)
            print("done", name, flush=True)


def identity(row):
    return tuple(row[k] for k in ("name", "frame", "sweep", "mode", "memory_mb", "version", "repetition"))


def index_bytes(row, dispatch):
    if not dispatch["pairs"] or dispatch["contact_index_declined"]:
        return 0
    kind, n, m = demo.SHAPES[row["name"]]
    columns = min(n, m)
    if row["version"] == "links":
        return 512 + 96 * columns
    # Labels form either one contiguous span per group or an ordinary
    # label interleaved with seven private singleton predecessors.
    groups = dispatch["contact_groups"]
    runs = 15 if kind == "runs" and row["sweep"] == "row" else groups
    return 512 + 24 * groups + min(4 * columns, 12 * runs)


def verify(data, cases=demo.SHAPES):
    check_meta(data["meta"])
    stores = data["stores"]
    require([(s["name"], s["layout"]) for s in stores] == [(n, LAYOUT) for n in cases],
            "missing or reordered base")
    for store in stores:
        require((store["graph_sha256"], store["triples"]) == demo.graph_facts(store["name"])[:2]
                and len(store["manifest_sha256"]) == 64 and store["bytes"] > 0, "bad store")
    rows = data["rows"]
    expected = [(name, *panel, i) for name in cases for panel in panels(name) for i in range(2)]
    require(list(map(identity, rows)) == expected, "attempt set or order changed")
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {v: Counter() for v in SOURCES}
    work = {}
    for row in rows:
        require((row["layout"], row["arm"]) == (LAYOUT, POLICY), "wrong physical or logical plan")
        statuses[row["version"]][row["status"]] += 1
        if row["status"] != "ok":
            continue
        demo.check_answer(row, refs, work, row["memory_mb"], allow_decline=True)
        log = row["dispatch"][0]
        require(log["contact_index_bytes"] == index_bytes(row, log), "incorrect index charge")
        if row["frame"] == "project-carry":
            require(log["project_gap"] == log["project_shared"] == 126
                    and log["project_fallback"] == 0, "projection changed")
    return dict(attempts=len(rows), statuses=statuses, comparisons=len(work))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    take = commands.add_parser("capture")
    for revision in SOURCES:
        take.add_argument(revision, type=Path)
    take.add_argument("private", type=Path)
    take.add_argument("--cases", nargs="+", choices=demo.SHAPES)
    pack = commands.add_parser("pack")
    pack.add_argument("private", type=Path)
    pack.add_argument("ledger", type=Path)
    commands.add_parser("verify").add_argument("ledger", type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
        result = verify(demo.packed(args.private), args.cases or demo.SHAPES)
    elif args.action == "pack":
        data = demo.packed(args.private)
        raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        with args.ledger.open("xb") as out:
            out.write(gzip.compress(raw, mtime=0))
        result = verify(data)
    else:
        result = verify(json.loads(gzip.decompress(args.ledger.read_bytes())))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
