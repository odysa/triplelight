"""Deterministic small cross-check. No page or time claim."""

from argparse import ArgumentParser
import hashlib
from pathlib import Path
import random
import struct
import subprocess

import bridge_check as audit
import bridge_grammar as grammar
import bridge_points as points
import bridge_limits as limits
import bridge_plan as plan
import flow_meter
from matrix import save
from order_receipts import strict
from order_siblings import feed_digest, producer
from resources import identity
from scale_policy import require

WORD = struct.Struct("<3Q")


def write_input(path):
    rows = {
        (j % 63, (13 * j * j + 7 * j) % 17, (19 * j + 3 * j * j) % 233)
        for j in range(20000)
    }
    rows.update((0, 1, k) for k in range(4000))
    rows.update((i, 2, 1) for i in range(4000))
    triples = sorted(rows) + sorted(rows)[::13]
    random.Random(435352).shuffle(triples)
    with path.open("x") as out:
        for i, k, j in triples:
            print(f"<urn:node:{i}> <urn:edge:{k}> <urn:node:{j}> .", file=out)
    return len(rows)


def physical(rows, order):
    axes = ["spo".index(v) for v in order]
    return b"".join(
        WORD.pack(*item) for item in sorted(tuple(r[k] for k in axes) for r in rows)
    )


def command(argv, output):
    with output.open("xb") as out, output.with_suffix(".log").open("xb") as err:
        subprocess.run(argv, stdout=out, stderr=err, check=True)


def inputs(suite, root):
    nt = root / "graph.nt"
    n = write_input(nt)
    store = root / "store"
    command(
        [
            suite / "triplelight",
            "build-disk",
            nt,
            store,
            "--parallel-load=1",
            "--orders=4",
        ],
        root / "build",
    )
    signatures = {p.name: identity(p) for p in store.iterdir()}
    index = sum(signatures[k]["bytes"] for k in ("spo", "pso", "pos", "osp"))
    info = dict(
        files=signatures,
        rows=n,
        index=index,
        metadata=signatures["MANIFEST"]["bytes"],
        dictionary=signatures["dictionary.unified"]["bytes"],
    )
    require(
        sum(x["bytes"] for x in signatures.values())
        == audit.storage(info, None)["total"],
        "unbilled file",
    )
    feeds, census, receipts = {}, {}, {}
    for order in plan.ORDERS:
        f = root / order
        f.mkdir()
        data = f / "raw"
        command(producer(suite / "production-feed", store, order), data)
        raw = data.read_bytes()
        if order == "spo":
            distinct = sorted(set(WORD.iter_unpack(raw)))
            require(len(distinct) == n, "wrong count")
        require(raw == physical(distinct, order), "different stream")
        receipt = strict(f / "raw.log")
        digest = feed_digest(receipt, order, n, feeds)
        require(digest == hashlib.sha256(raw).hexdigest(), "ordered SHA")
        feeds[order] = digest
        receipts[order] = receipt
        if order in ("spo", "pos"):
            args = [suite / "census", order, data]
            if order == "spo":
                args.append(str(grammar.CAP))
            command(args, f / "stdout")
            census[order] = grammar.counters(f / "stdout")
            require(census[order]["rows"] == n, "census drift")
    bounds = {}
    for arm in ("D", "F", "P"):
        folder = root / ("plan-" + arm)
        folder.mkdir()
        bounds[arm] = limits.measure(
            arm, suite, root, dict(store=info, census=census), folder
        )
        limits.check(arm, dict(limits=bounds, store=info, census=census), folder)
    return dict(
        store=info,
        feeds=feeds,
        receipts=receipts,
        census=census,
        limits=bounds,
        nt=identity(nt),
    )


def panel(suite, root, arm, source):
    image = root / arm / "build" / "image"
    n = source["store"]["rows"]
    scans = {}
    for phase in plan.schedule(arm, n):
        # Exercise each operation once. No cache treatment on this fixture.
        if phase.state != "cold":
            continue
        folder = root / arm / phase.action
        folder.mkdir(parents=True)
        feeds = {
            k: producer(suite / "production-feed", root / "store", k)
            for k in phase.orders
        }
        command = phase.worker(suite, image, root, source)
        use = flow_meter.run(folder, feeds, command, 60, reserve=0, rss_limit=1 << 32)
        save(folder / "resources.json", use)
        require(
            use["status"] == "ok" and not (folder / "stderr").read_bytes(),
            "worker failed",
        )
        for k in feeds:
            require(
                strict(folder / (k + ".log")) == source["receipts"][k], "reader drift"
            )
        if phase.action == "build":
            save(folder / "image.json", identity(image))
            if arm in ("F", "P"):
                save(
                    folder / "columns.json",
                    grammar.inspect(
                        image, points.count if arm == "P" else grammar.grammar_count
                    ),
                )
            built = audit.constructed(folder, phase, source)
            built["header"].pop("ns", None)
        else:
            scan = audit.scanned(folder, phase, built, feeds)
            scans[phase.action] = {
                k: v for k, v in scan.items() if k != "ns" and not k.endswith("_ns")
            }
    require(identity(image) == built["image"], "image changed")
    return dict(
        build=built, scans=scans, storage=audit.storage(source["store"], built["image"])
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir()
    suite = args.suite.resolve()
    source = inputs(suite, root)
    summary = dict(
        schema="physical-example-v1",
        source=source,
        A=audit.storage(source["store"], None),
    )
    for arm in ("D", "E", "F", "P"):
        summary[arm] = panel(suite, root, arm, source)
    save(root / "example.json", summary)


if __name__ == "__main__":
    main()
