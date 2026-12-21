"""Replay the 10M five-policy panel with packed append-only discovery pages."""

from argparse import ArgumentParser
import json
from pathlib import Path
import time

import audit
import campaign
import larger
import resident

HIGHER = "2f939dfce7712e3e2b379710aad05124efd4cd2a514f27d8437fc9a590d7f3d8"
SCHEMA = "head-paged-v1"
HERE = Path(__file__).resolve().parent
KEYS = [(s, m) for s in larger.SCHEDULES for m in ("cache", "product")]


def inputs(archive):
    files = [archive / (key + ".jsonl") for key in ("primary", "extra", "larger")]
    parents = larger.parents(*files[:2])
    if audit.digest(files[2]) != HIGHER:
        raise ValueError("changed higher-cap comparison")
    higher, status = larger.verify(files[2], parents)
    if not all(all(pair) for pair in status["status"].values()):
        raise ValueError("incomplete comparison")
    return parents[0][0]["oracle"], higher


def lineage(exe, oracle):
    return dict(
        schema=SCHEMA,
        primary=larger.PRIMARY,
        extra=larger.EXTRA,
        higher=HIGHER,
        cap=audit.LIMIT,
        exe=exe,
        oracle=oracle,
        runner=audit.digest(__file__),
        observer=audit.digest(resident.__file__),
    )


def timing_guard(call):
    if (
        not 0 < call["peak"] < audit.RSS
        or not 0 < call["footprint"] < audit.RSS
        or not 0 <= call["group_rss"] < audit.RSS
        or (call["samples"] > 0) != (call["group_rss"] > 0)
        or call["samples"] < 0
        or (call["samples"] > 0) != (call["virtual"] > 0)
    ):
        raise ValueError("invalid nested memory observations")


def ledger(packet, row):
    bill = row["paging"]
    count = sum(row[k]["reached"] for k in ("left", "right"))
    classes = sum(row[k]["classes"] for k in ("left", "right"))
    traced = "proof" in row
    width = 20 if traced else 8
    longest = max((len(item) - 2 for item in row.get("path", [])), default=0)
    if (
        bill["fixed"] != 65536
        or bill["margin"] != 64 * bill["allocations"]
        or not bill["allocations"] >= bill["pages"] > 0
        or (traced and bill["pages"] % 2)
        or bill["inputs"] != 16 * (len(packet["left"]) + len(packet["right"]))
        or bill["output"] != 8 * longest
        or row.get("proof", {}).get("buffer", 0) != bill["output"]
        or bill["populated"] != width * count
        or bill["page_bytes"] != (2560 if traced else 2048) * bill["pages"]
        or not 0 <= bill["page_bytes"] - bill["populated"] <= 255 * width * classes
        or bill["requested"]
        < sum(bill[k] for k in ("superseded", "inputs", "output", "page_bytes"))
        or sum(bill[k] for k in ("requested", "fixed", "margin"))
        != row["result"]["reserved"]
    ):
        raise ValueError("incorrect memory charge")


def replay(old, row):
    # Schedules 1..3 predate the service/residual counters.
    for key, before in old.items():
        after = row[key]
        if key == "proof":
            after = {**after, "buffer": before["buffer"], "vectors": before["vectors"]}
        elif key == "result":
            after = {**after, "reserved": before["reserved"]}
        elif key == "work":
            added = 257 * row["paging"]["pages"]
            after = {**after, "buffered": after["buffered"] - added}
        if before != after:
            raise ValueError(f"changed search or witness {key}")


def compare(cases, old):
    packet = json.loads(old["packet"])
    state = old["cases"]["forward_cache"]["counters"]["open"]
    status, edges = larger.inspect(
        dict(cases=cases), packet, state, larger.SCHEDULES, audit.LIMIT
    )
    for key, call in cases.items():
        timing_guard(call)
        row = call["counters"]
        if "refusal" not in row:
            ledger(packet, row)
            replay(old["cases"][key]["counters"], row)
    return dict(
        status=status, verified=len(edges), sha256=audit.edge_digest(edges)
    ), edges


def query(exe, image, packet, schedule, mode):
    def axis(key):
        return ",".join(str(x) for pair in packet[key] for x in pair)

    return resident.worker(
        [
            exe,
            mode,
            "page-" + schedule,
            image,
            audit.LIMIT,
            packet["predicate"],
            axis("left"),
            axis("right"),
        ]
    )


def run(args, meta, old):
    raw = campaign.physical(args.sources, larger.NAME)
    until = time.monotonic() + 16 * 60

    def identity():
        if (
            audit.digest(raw) != old["source"]
            or audit.digest(args.image) != audit.BIG
            or audit.digest(args.exe) != meta["exe"]
            or audit.digest(args.oracle) != meta["oracle"]
        ):
            raise ValueError("changed input or executable")

    campaign.check_space(args.out.parent)
    identity()
    packet = json.loads(old["packet"])
    with args.out.open("x") as out:

        def save(item):
            print(json.dumps(item, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), lineage=meta))
        oracle = resident.worker([args.oracle, raw, packet["predicate"]], json.loads)
        if oracle.pop("counters") != packet:
            raise ValueError("independent distances disagree")
        save(dict(oracle=oracle))
        cases = {}
        for s, mode in KEYS:
            key = f"{s}_{mode}"
            try:
                campaign.check_space(args.out.parent)
                if time.monotonic() + campaign.TIMEOUT >= until:
                    raise ValueError("insufficient lease")
                call = query(args.exe, args.image, packet, s, mode)
            except (ValueError, OSError) as error:
                call = dict(error=str(error))
            cases[key] = call
            save(dict(key=key, result=call))
            fields = call.get("counters", {})
            print(
                key,
                call.get("error", fields.get("refusal", fields.get("result"))),
                flush=True,
            )
        report, edges = compare(cases, old)
        audit.validate_rows(raw, packet, edges)
        identity()
        save(dict(finish=campaign.now(), receipt=report))


def verify(path, meta, old):
    header, result, *items, last = map(json.loads, path.read_text().splitlines())
    if header["lineage"] != meta:
        raise ValueError("incorrect lineage")
    timing_guard(result["oracle"])
    if [r["key"] for r in items] != [f"{s}_{m}" for s, m in KEYS]:
        raise ValueError("missing or reordered call")
    cases = {item["key"]: item["result"] for item in items}
    report, _ = compare(cases, old)
    if report != last["receipt"]:
        raise ValueError("incorrect receipt")
    return report, cases


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--archive", type=Path, default=HERE.parents[2] / "results/spans/heads"
    )
    parser.add_argument("--exe-sha256", required=True)
    for name in ("exe", "oracle", "image", "sources"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    oracle, old = inputs(args.archive)
    meta = lineage(args.exe_sha256, oracle)
    if args.exe:
        if not all([args.oracle, args.sources, args.image]):
            parser.error("missing worker or input")
        run(args, meta, old)
    report, _ = verify(args.out, meta, old)
    print(report)


if __name__ == "__main__":
    main()
