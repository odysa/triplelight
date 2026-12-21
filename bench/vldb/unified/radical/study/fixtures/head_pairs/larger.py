"""One isolated 10M rerun at a higher allocation allowance, all five schedules."""

from argparse import ArgumentParser
import json
from pathlib import Path
import time

import audit
import campaign
import credit


PRIMARY = "a91dd6a5860af2e052e1e084e176df3d09d36a1b71ee677fd5f2e74456ffaca3"
EXTRA = "43c13d1c1d2aa727075e6b4ff755d326f1d6262af58222e6e8203edbbbae8ec8"
SCHEDULES = audit.SCHEDULES + credit.SCHEDULES
CAP = 1536 << 20
NAME = "10m-adaptive"


def parents(primary, extra):
    if audit.digest(primary) != PRIMARY or audit.digest(extra) != EXTRA:
        raise ValueError("wrong parent receipt")

    def load(path):
        rows = list(map(json.loads, path.read_text().splitlines()))
        meta, last = rows[0], rows[-2]
        if last["name"] != NAME or last["image"] != audit.BIG:
            raise ValueError("wrong final graph")
        return meta, last

    a, b = load(primary), load(extra)
    if any(a[1][k] != b[1][k] for k in ("packet", "bytes", "source")):
        raise ValueError("unmatched inputs")
    return a, b


def query(exe, image, packet, mode, schedule):
    def axis(key):
        return ",".join(str(x) for pair in packet[key] for x in pair)

    return campaign.command(
        [
            exe,
            mode,
            schedule,
            image,
            CAP,
            packet["predicate"],
            axis("left"),
            axis("right"),
        ]
    )


def check_call(case, mode, schedule, state, packet, cap):
    if not 0 < case["peak"] < audit.RSS:
        raise ValueError("worker peak")
    c = case["counters"]
    if c["open"] != state or ("cache" in c) != (mode == "cache"):
        raise ValueError("invalid activation or opening")
    if "refusal" in c:
        refusal = c["refusal"]
        if not refusal["bound"] > refusal["limit"] == cap or set(c) & {
            "result",
            "left",
            "right",
            "rectangle",
            "path",
            "proof",
            "source",
            "target",
        }:
            raise ValueError("invalid refusal or partial answer")
        return None
    audit.search(packet, c, schedule, cap)
    if schedule in credit.SCHEDULES:
        credit.measure(schedule, c)
    return c


def same_search(a, b):
    for key in (
        "open",
        "checks",
        "left",
        "right",
        "meter",
        "left_units",
        "right_units",
    ):
        if a.get(key) != b.get(key):
            raise ValueError("different search counters")
    for group, metric in (("work", "buffered"), ("result", "reserved")):
        x, y = a[group], b[group]
        if x[metric] > y[metric] or {**x, metric: y[metric]} != y:
            raise ValueError("inconsistent trace")


def inspect(event, packet, state, schedules, cap):
    edges = set()
    status = {}
    for policy in schedules:
        a, b = (
            check_call(
                event["cases"][f"{policy}_{mode}"], mode, policy, state, packet, cap
            )
            for mode in ("cache", "product")
        )
        status[policy] = [a is not None, b is not None]
        if a is not None and b is not None:
            same_search(a, b)
        if b is not None:
            edges.update(audit.witnesses(packet, b, audit.cells(packet)))
    if len(event["cases"]) != 2 * len(schedules):
        raise ValueError("changed schedule")
    return status, edges


def compare(event, parent):
    a, b = parent
    state = a[1]["cases"]["forward_cache"]["counters"]["open"]
    packet = json.loads(a[1]["packet"])
    status, edges = inspect(event, packet, state, SCHEDULES, CAP)
    for _, prior in (a, b):
        for key, row in prior["cases"].items():
            old = row["counters"]
            if "refusal" not in old and old != event["cases"][key]["counters"]:
                raise ValueError("budget changed a completed execution")
    report = dict(status=status, verified=len(edges), sha256=audit.edge_digest(edges))
    return report, edges


def run(args, parent):
    (a, first), (b, _) = parent
    until = time.monotonic() + 17 * 60
    raw = campaign.physical(args.sources, NAME)
    packet = json.loads(first["packet"])
    hashes = [audit.digest(f) for f in (args.fixed, args.adaptive, args.oracle)]
    if (
        hashes != [a["executable"], b["executable"], a["oracle"]]
        or a["oracle"] != b["oracle"]
    ):
        raise ValueError("changed worker")
    if audit.digest(raw) != first["source"] or audit.digest(args.image) != audit.BIG:
        raise ValueError("changed input")
    with args.out.open("x") as writer:

        def save(record):
            print(json.dumps(record, separators=(",", ":")), file=writer, flush=True)

        save(
            dict(
                schema="head-allowance-v1",
                primary=PRIMARY,
                extra=EXTRA,
                start=campaign.now(),
                hashes=hashes,
                cap=CAP,
                script=audit.digest(__file__),
            )
        )
        oracle = campaign.command([args.oracle, raw, packet["predicate"]], json.loads)
        if oracle.pop("counters") != packet:
            raise ValueError("changed raw distance matrix")
        save(dict(oracle=oracle))
        event = dict(cases={})
        for s in SCHEDULES:
            worker = args.fixed if s in audit.SCHEDULES else args.adaptive
            for mode in ("cache", "product"):
                campaign.check_space(args.out.parent)
                key = f"{s}_{mode}"
                try:
                    if time.monotonic() + campaign.TIMEOUT >= until:
                        raise ValueError("insufficient lease")
                    row = query(worker, args.image, packet, mode, s)
                except (ValueError, OSError) as error:
                    row = dict(error=str(error))
                event["cases"][key] = row
                save(dict(key=key, result=row))
                print(
                    key,
                    row.get(
                        "error", row.get("counters", {}).get("refusal", "returned")
                    ),
                    flush=True,
                )
        report, edges = compare(event, parent)
        audit.validate_rows(raw, packet, edges)
        if (
            hashes
            != [audit.digest(f) for f in (args.fixed, args.adaptive, args.oracle)]
            or audit.digest(raw) != first["source"]
            or audit.digest(args.image) != audit.BIG
        ):
            raise ValueError("mutation during trial")
        save(dict(finish=campaign.now(), receipt=report))


def verify(path, parent, sources=None):
    meta, oracle, *items, end = map(json.loads, path.read_text().splitlines())
    (a, first), (b, _) = parent
    if (
        meta["schema"] != "head-allowance-v1"
        or meta["cap"] != CAP
        or meta["primary"] != PRIMARY
        or meta["extra"] != EXTRA
        or meta["hashes"] != [a["executable"], b["executable"], a["oracle"]]
        or not 0 < oracle["oracle"]["peak"] < audit.RSS
    ):
        raise ValueError("incorrect lineage")
    if [i["key"] for i in items] != [
        f"{s}_{m}" for s in SCHEDULES for m in ("cache", "product")
    ]:
        raise ValueError("missing calls")
    event = {**first, "cases": {i["key"]: i["result"] for i in items}}
    event.pop("error", None)
    report, edges = compare(event, parent)
    if report != end["receipt"]:
        raise ValueError("bad receipt")
    if sources is not None:
        raw = campaign.physical(sources, NAME)
        if audit.digest(raw) != first["source"]:
            raise ValueError("changed source")
        audit.validate_rows(raw, json.loads(first["packet"]), edges)
    return event, report


def main():
    p = ArgumentParser(description=__doc__)
    for k in ("out", "primary", "extra"):
        p.add_argument(k, type=Path)
    for k in ("fixed", "adaptive", "oracle", "sources", "image"):
        p.add_argument("--" + k, type=Path)
    args = p.parse_args()
    baseline = parents(args.primary, args.extra)
    if args.fixed:
        if not all((args.adaptive, args.oracle, args.sources, args.image)):
            p.error("missing worker or input")
        run(args, baseline)
    _, report = verify(args.out, baseline, None if args.fixed else args.sources)
    print(report)


if __name__ == "__main__":
    main()
