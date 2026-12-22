"""Compare startup on identical split images against an all-point control."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys

import mixed
from mixed import audit, campaign, resident, total

TOLLS = (0, *mixed.TOLLS)
LEDGER = mixed.PRIMARY.with_name("mixed.jsonl")
OLD = "0510e905974cd6569777e0a55b8e8c7dd96fde2f9db87cb10b2ab02e97ec083b"


def lineage(binary):
    if audit.digest(LEDGER) != OLD:
        raise ValueError("different split ledger")
    result = mixed.lineage(binary)
    result["schema"] = "slots-1"
    result["mixed"] = OLD
    result["scripts"]["slots.py"] = audit.digest(Path(__file__))
    return result


def run(out, meta, exe, source):
    def check():
        if audit.digest(exe) != meta["exe"]:
            raise ValueError("different worker")
        for name, digest in meta["input"].items():
            if audit.digest(campaign.physical(source, name)) != digest:
                raise ValueError("different graph")

    campaign.check_space(out.parent)
    check()
    with out.open("x") as dest:

        def save(entry):
            print(json.dumps(entry, separators=(",", ":")), file=dest, flush=True)

        save(dict(start=campaign.now(), meta=meta))
        for graph, toll in product(mixed.INPUTS, TOLLS):
            data = (
                ["file", campaign.physical(source, graph)]
                if graph in mixed.staircase.REAL
                else [graph]
            )
            arm = f"direct-mixed-{toll}" if toll else "direct-points"
            try:
                campaign.check_space(out.parent)
                call = resident.worker([exe, "probe", arm, *data])
            except (ValueError, OSError) as error:
                call = dict(error=str(error))
            save(dict(graph=graph, toll=toll, call=call))
            print(graph, toll, call.get("error", "ok"), flush=True)
        check()
        save(dict(finish=campaign.now()))


def validate(call, toll, reference):
    if not 0 < call["peak"] < audit.RSS or not 0 < call["footprint"] < audit.RSS:
        raise ValueError("invalid peak")
    if not 0 <= call["group_rss"] < audit.RSS:
        raise ValueError("invalid group observation")
    row = call["counters"]
    checks = row["slots"]
    if toll:
        observed = {k: v for k, v in row.items() if k != "slots"}
        if observed != reference:
            raise ValueError("a fixed field changed")
    else:
        n = row["input"]["rows"]
        if row["input"] != reference["input"] or row["terms"] != reference["terms"]:
            raise ValueError("different probes, graph or catalog")
        if row["split"] != dict(toll=0, chains=0, points=n, phases=0):
            raise ValueError("wrong point control")
        if row["probe"]["decoded"] != 18 or any(
            row[k]["decoded"] != n for k in mixed.staircase.ORDERS
        ):
            raise ValueError("incomplete queries")
        if total(row["image"]) != 339 + sum(
            total(row[k]) for k in ("terms", "routing", "directory")
        ):
            raise ValueError("control inventory")
        if row["directory"]["framing"] != 34 * sum(
            row["input"][k] < n for k in ("subjects", "labels")
        ):
            raise ValueError("nonempty domain masks must be implicit")
    r = row["split"]["points"]
    a, b, c = (checks[x] for x in ("row", "label", "bonds"))
    if max(a, b) + c > max(0, r - 1):
        raise ValueError("disjoint mandatory and linked cuts")
    if r and (a >= row["input"]["subjects"] or b >= row["input"]["labels"]):
        raise ValueError("mandatory cuts exceed available coordinates")
    if r and a + b + c + 2 > row["input"]["subjects"] + row["input"]["labels"]:
        raise ValueError("insufficient cuts")
    if r == 0 and checks["reads"] != row["opening"]["reads"]:
        raise ValueError("unnecessary point work")
    return row


def advantage(cost, packet, other, other_cost):
    # First or last positive whole packet count with strictly less work.
    initial = cost - other[other_cost]["reads"]
    slope = packet - other["probe"]["reads"]
    if slope < 0:
        return f">={max(1, initial // -slope + 1)}"
    if slope > 0:
        limit = (-initial - 1) // slope
        return f"<={limit}" if limit > 0 else "none"
    return "all" if initial < 0 else "none"


def inspect(out, meta, details):
    first, *body, last = map(json.loads, out.read_text().splitlines())
    if first["meta"] != meta or not last["finish"]:
        raise ValueError("lineage")
    _, *old, _ = map(json.loads, LEDGER.read_text().splitlines())
    _, *base, _ = map(json.loads, mixed.PRIMARY.read_text().splitlines())
    frozen = {(x["graph"], x["toll"]): x["call"]["counters"] for x in old}
    guarded = {x["graph"]: x["call"]["counters"] for x in base if x["arm"] == "guarded"}
    counts = Counter()
    points = {}
    if details:
        print(
            "graph toll k r image directory old direct probe peak row label bonds old_vs_f direct_vs_f direct_vs_points"
        )
    for record, key in zip(body, product(mixed.INPUTS, TOLLS), strict=True):
        graph, toll = key
        if (record["graph"], record["toll"]) != key:
            raise ValueError("incomplete or reordered panel")
        call = record["call"]
        if "error" in call:
            counts["error"] += 1
            if details:
                print(graph, toll, "failure", call["error"])
            continue
        row = validate(call, toll, frozen[graph, toll or 2])
        counts["success"] += 1
        a, b = row["opening"]["reads"], row["slots"]["reads"]
        counts["opening." + ("less" if b < a else "equal" if b == a else "more")] += 1
        probe = row["probe"]["reads"]
        direct = "-"
        if not toll:
            points[graph] = row
        elif graph in points:
            ref = points[graph]
            direct = advantage(b, probe, ref, "slots")
            for name, x, y in [
                ("image", total(row["image"]), total(ref["image"])),
                ("probe", probe, ref["probe"]["reads"]),
            ]:
                counts[
                    name + "." + ("less" if x < y else "equal" if x == y else "more")
                ] += 1
        if details:
            print(
                graph,
                toll,
                row["split"]["chains"],
                row["split"]["points"],
                total(row["image"]),
                total(row["directory"]),
                a,
                b,
                probe,
                call["peak"],
                *(row["slots"][x] for x in ("row", "label", "bonds")),
                advantage(a, probe, guarded[graph], "opening"),
                advantage(b, probe, guarded[graph], "opening"),
                direct,
            )
    print(dict(counts), file=sys.stderr)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--sha256", required=True)
    p.add_argument("--exe", type=Path)
    p.add_argument("--sources", type=Path)
    args = p.parse_args()
    meta = lineage(args.sha256)
    if args.exe:
        if not args.sources:
            p.error("source path required")
        run(args.out, meta, args.exe, args.sources)
    inspect(args.out, meta, not args.exe)


if __name__ == "__main__":
    main()
