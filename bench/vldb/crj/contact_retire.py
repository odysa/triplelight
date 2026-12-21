#!/usr/bin/env python3
"""Paired retirement and immutable-group controls on one release and identical stores."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import platform

import contact_demo as demo
from contact_demo import require
from contact_pressure import DEADLINE, LAYOUT, provenance

SOURCE = "bfaf463ef6dc7391bfb2133a8b10a65e05154656"
TREE = "c806215635f5c8f0941285a1ef5f238b01c19ecf"
ARMS = ("contact-groups", "contact-retire")


def panels(name):
    frames = ("control", "project-carry") if name == "billion-cell" else ("control",)
    for f, frame in enumerate(frames):
        for s, sweep in enumerate(("row", "column")):
            for m, mode in enumerate(demo.FILES):
                for arm in ARMS[::(-1 if (f + s + m) % 2 else 1)]:
                    yield frame, sweep, mode, arm


def check_meta(meta):
    require((meta["source"], meta["tree"]) == (SOURCE, TREE), "wrong build")
    require(meta["query_sha256"] == demo.checksum(demo.QUERY) and meta["timeout_s"] == DEADLINE
            and meta["memory_mb"] == 128, "wrong query or settings")
    require(set(meta["binaries"]) == set(demo.FILES)
            and all(len(h) == 64 for h in meta["binaries"].values()), "missing binary hash")


def capture(args):
    demo.fresh_env()
    release = args.release.resolve()
    root = args.private.resolve()
    meta = dict(**provenance(release), machine=platform.machine(), os=platform.system(),
                query_sha256=demo.checksum(demo.QUERY), timeout_s=DEADLINE, memory_mb=128)
    check_meta(meta)
    root.mkdir(mode=0o700)
    (root / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
    with (root / "stores.jsonl").open("x") as stores, (root / "raw.jsonl").open("x") as log:
        for name in args.cases or demo.ALL:
            base = root / f"{name}-{LAYOUT}"
            store = demo.build(root, release / demo.FILES["http"], name, LAYOUT)
            print(json.dumps(store, sort_keys=True), file=stores, flush=True)
            for frame, sweep, mode, arm in panels(name):
                flags = demo.worker_args(base / "store", store["triples"], arm, frame, sweep)
                flags.timeout = DEADLINE
                if args.paired_control and arm == "contact-retire":
                    flags.crj = "paired"
                prefix = base / "-".join((frame, sweep, mode, arm))
                for row in demo.run_one(prefix, release / demo.FILES[mode], mode, flags):
                    row.update(name=name, layout=LAYOUT, arm=arm, frame=frame, sweep=sweep, mode=mode)
                    print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=log, flush=True)
                    if row["status"] != "ok":
                        print("failure", name, frame, sweep, mode, arm, row["status"], flush=True)
            print("done", name, flush=True)


def check_retirement(row):
    name = row["name"]
    kind, n, m = demo.ALL[name]
    log = row["dispatch"][0]
    labels, pairs = log["contact_groups"], log["pairs"]
    cost = 516 + 28 * labels + 4 * min(n, m) + 16 * max(n, m)
    require(log["contact_index_bytes"] == (cost if pairs else 0), "wrong mutable roster charge")
    negative = log["contact_negative_pairs"]
    sources, targets = log["contact_closed_rows"], log["contact_closed_columns"]
    require(0 <= negative <= min(pairs, n + m - 1, sources + targets), "negative forest bound")
    require(sources <= max(n, m) and targets <= min(n, m), "role retired twice")
    require(0 <= log["contact_replaced_pairs"] <= log["contact_future_pairs"]
            and log["contact_future_pairs"] + log["contact_forward_pairs"] <= log["edges"],
            "credit without a distinct arrival")
    if kind == "blocks":
        visits, forward, future, replaced = ((80, 612, 317, 293) if row["sweep"] == "row"
                                              else (74, 576, 282, 240))
        require(pairs == negative == visits and log["contact_forward_pairs"] == forward
                and log["contact_future_pairs"] == future and log["contact_replaced_pairs"] == replaced,
                "overlapping row payments")
    if kind == "diagonal":
        require(sources == targets == negative == 1 and log["contact_forward_pairs"] == n - 1
                and log["contact_future_pairs"] == n - 1, "hub role payment")
    if kind in ("gap", "runs"):
        require(negative == pairs == (1 if kind == "gap" else 7), "missed negative retirement")
    if kind == "forest":
        require(pairs == negative == 2 * n - 1 and sources == targets == n, "loose negative ladder")


def compare(rows):
    paired = defaultdict(dict)
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        paired[name, frame, sweep, mode, i][arm] = row
    statuses = Counter()
    for both in paired.values():
        left, right = (both[arm] for arm in ARMS)
        statuses[(left["status"], right["status"])] += 1
        if left["status"] == right["status"] == "ok":
            a, b = left["dispatch"][0], right["dispatch"][0]
            for key in ("events", "edges", "rounds", "seeks", "frame_advances", "contact_events",
                        "contact_reserved", "contact_redeemed", "contact_reverse_pairs"):
                require(a[key] == b[key], f"retirement changed {key}")
            require(a["pairs"] >= b["pairs"], "more explicit visits")
    return {f"{a}/{b}": n for (a, b), n in sorted(statuses.items())}


def rejected(row, refs):
    """The first driver requested paired traversal, incompatible with this policy."""
    plans = [p for p in row["plans"] if p["shape"] == "rectangle"]
    require(len(plans) == 1 and plans[0]["outcome"] == "Declined" and not row["factors"],
            "unexpected retirement receipt in paired control")
    if row["status"] == "ok":
        require((row["typed"], row.get("cell")) == refs[row["name"]], "wrong fallback count")
        require(len(row["dispatch"]) == 1 and row["dispatch"][0]["strategy"] == "paired"
                and "contact_policy" not in row["dispatch"][0], "wrong fallback mode")
    else:
        require(row["status"] == "memory_limit" and not row["dispatch"], "unexpected refusal")


def verify(data, cases=demo.ALL, paired_control=False):
    check_meta(data["meta"])
    stores = data["stores"]
    require([(s["name"], s["layout"]) for s in stores] == [(n, LAYOUT) for n in cases],
            "missing or reordered base")
    for s in stores:
        require((s["graph_sha256"], s["triples"]) == demo.graph_facts(s["name"])[:2]
                and len(s["manifest_sha256"]) == 64 and s["bytes"] > 0, "bad store")
    expected = [(name, LAYOUT, arm, frame, sweep, mode, i) for name in cases
                for frame, sweep, mode, arm in panels(name) for i in range(2)]
    rows = data["rows"]
    require(list(map(demo.identity, rows)) == expected, "attempt set or order changed")
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {v: Counter() for v in ARMS}
    work = {}
    for row in rows:
        arm, name = row["arm"], row["name"]
        statuses[arm][row["status"]] += 1
        if paired_control and arm == "contact-retire":
            rejected(row, refs)
            continue
        if row["status"] != "ok":
            require(row["status"] == "timeout", "unknown failure")
            continue
        demo.check_answer(row, refs, work)
        kind, n, m = demo.ALL[name]
        log = row["dispatch"][0]
        if arm == "contact-retire":
            check_retirement(row)
        if kind in ("lag", "bridge", "private") or (kind == "forest" and arm == "contact-groups"):
            require(log["pairs"] == n*m, "wrong dense exception set")
        if kind in ("bridge", "forest"):
            require(log["events"] == 10*n - 4, "unexpected ladder or bridge cost")
        if row["frame"] == "project-carry":
            require(log["project_gap"] == log["project_shared"] == 126
                    and log["project_fallback"] == 0, "projection changed")
    return dict(attempts=len(rows), statuses=statuses, matched=None if paired_control else compare(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    take = commands.add_parser("capture")
    take.add_argument("release", type=Path)
    take.add_argument("private", type=Path)
    take.add_argument("--cases", nargs="+", choices=demo.ALL)
    pack = commands.add_parser("pack")
    pack.add_argument("private", type=Path)
    pack.add_argument("ledger", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("ledger", type=Path)
    for action in (take, pack, check):
        action.add_argument("--paired-control", action="store_true",
                            help="reproduce the rejected driver with paired search for retirement")
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
        result = verify(demo.packed(args.private), args.cases or demo.ALL, args.paired_control)
    elif args.action == "pack":
        data = demo.packed(args.private)
        raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        with args.ledger.open("xb") as out:
            out.write(gzip.compress(raw, mtime=0))
        result = verify(data, paired_control=args.paired_control)
    else:
        result = verify(json.loads(gzip.decompress(args.ledger.read_bytes())), paired_control=args.paired_control)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
