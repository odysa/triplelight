"""One active endpoint at a time. Preserve both higher and paged controls."""

from argparse import ArgumentParser
import json
from pathlib import Path
import time

import audit
import campaign
import larger
import paged
import resident
import retirement

ORIGINAL = "20af12d5120a7a9068f8ded88f8adab127388165cb089efda1db1a18edb68417"
PAGES = "44e0e077eb84eb120dc215b172da0a1208eb4a92b1e8e89a52d2ad4f5b7fc383"
KEYS = [(s, m) for s in ("forward", "reverse") for m in ("cache", "product")]


def parents(archive):
    oracle, higher = paged.inputs(archive)
    path = archive / "paged.jsonl"
    if audit.digest(path) != PAGES:
        raise ValueError("different page comparison")
    report, prior = paged.verify(path, paged.lineage(ORIGINAL, oracle), higher)
    if not all(all(v) for v in report["status"].values()):
        raise ValueError("incomplete parent")
    return oracle, higher, prior


def lineage(exe, oracle):
    return dict(
        schema="head-serial-1",
        pages=PAGES,
        higher=paged.HIGHER,
        cap=audit.LIMIT,
        exe=exe,
        oracle=oracle,
        scripts={
            n: audit.digest(paged.HERE / n)
            for n in ("serial.py", "retirement.py", "admission.py", "resident.py")
        },
    )


def query(exe, image, packet, schedule, mode):
    def axis(key):
        return ",".join(str(x) for pair in packet[key] for x in pair)

    return resident.worker(
        [
            exe,
            mode,
            "serial-" + schedule,
            image,
            audit.LIMIT,
            packet["predicate"],
            axis("left"),
            axis("right"),
        ]
    )


def compare(cases, higher, prior):
    packet = json.loads(higher["packet"])
    truth = audit.cells(packet)
    state = prior["forward_cache"]["counters"]["open"]
    status = {}
    edges = set()
    for s, m in KEYS:
        key = f"{s}_{m}"
        call = cases[key]
        paged.timing_guard(call)
        row = larger.check_call(call, m, s, state, packet, audit.LIMIT)
        status[key] = row is not None
        if row is None:
            continue
        if m == "product":
            edges.update(audit.witnesses(packet, row, truth))
        backward = s == "reverse"
        retirement.memory(packet, row, backward)
        for controls in (higher["cases"], prior):
            retirement.replay(controls[key]["counters"], row, backward)
        if m == "product" and status[s + "_cache"]:
            before = cases[s + "_cache"]["counters"]["retire"]
            after = row["retire"]
            if any(before[k] != after[k] for k in ("backward", "longest", "cleared")):
                raise ValueError("inconsistent active queue histories")
    return dict(
        status=status, verified=len(edges), sha256=audit.edge_digest(edges)
    ), edges


def run(args, meta, higher, prior):
    raw = campaign.physical(args.sources, larger.NAME)
    packet = json.loads(higher["packet"])
    due = time.monotonic() + 11 * 60

    def check():
        if (
            audit.digest(args.exe) != meta["exe"]
            or audit.digest(args.oracle) != meta["oracle"]
            or audit.digest(raw) != higher["source"]
            or audit.digest(args.image) != audit.BIG
        ):
            raise ValueError("wrong input or binary")

    campaign.check_space(args.out.parent)
    check()
    with args.out.open("x") as out:

        def save(item):
            print(json.dumps(item, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), lineage=meta))
        oracle = resident.worker([args.oracle, raw, packet["predicate"]], json.loads)
        if oracle.pop("counters") != packet:
            raise ValueError("changed independently reconstructed distances")
        save(dict(oracle=oracle))
        cases = {}
        for s, m in KEYS:
            key = f"{s}_{m}"
            try:
                campaign.check_space(args.out.parent)
                if time.monotonic() + campaign.TIMEOUT >= due:
                    raise ValueError("insufficient lease")
                row = query(args.exe, args.image, packet, s, m)
            except (ValueError, OSError) as error:
                row = dict(error=str(error))
            save(dict(key=key, result=row))
            cases[key] = row
            c = row.get("counters", {})
            print(key, row.get("error", c.get("refusal", c.get("result"))), flush=True)
        report, edges = compare(cases, higher, prior)
        audit.validate_rows(raw, packet, edges)
        check()
        save(dict(finish=campaign.now(), receipt=report))


def verify(path, meta, higher, prior):
    start, oracle, *items, last = map(json.loads, path.read_text().splitlines())
    if start["lineage"] != meta:
        raise ValueError("changed lineage")
    paged.timing_guard(oracle["oracle"])
    if [r["key"] for r in items] != [f"{s}_{m}" for s, m in KEYS]:
        raise ValueError("reordered or missing calls")
    cases = {row["key"]: row["result"] for row in items}
    report, _ = compare(cases, higher, prior)
    if report != last["receipt"]:
        raise ValueError("incorrect report")
    return report, cases


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--archive", type=Path, default=paged.HERE.parents[2] / "results/spans/heads"
    )
    p.add_argument("--exe-sha256", required=True)
    for name in ("exe", "oracle", "image", "sources"):
        p.add_argument("--" + name, type=Path)
    args = p.parse_args()
    oracle, higher, prior = parents(args.archive)
    meta = lineage(args.exe_sha256, oracle)
    if args.exe:
        if not all([args.oracle, args.image, args.sources]):
            p.error("missing worker or input")
        run(args, meta, higher, prior)
    report, _ = verify(args.out, meta, higher, prior)
    print(report)


if __name__ == "__main__":
    main()
