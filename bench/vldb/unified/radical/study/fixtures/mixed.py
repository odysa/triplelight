"""Fixed tolls for the staircase and point permutation, using the frozen first panel."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys

import staircase
from staircase import audit, campaign, resident, total

INPUTS = staircase.GENERATED + staircase.REAL
TOLLS = (2, 4, 8, 16)
PRIMARY = staircase.HERE.parent.parent / "results/staircase/primary.jsonl"
EXPECTED = "104fe2f7dd513747a10e12b97381fa479661a7fb040870f3744b7eff06c55bc6"


def lineage(binary):
    if audit.digest(PRIMARY) != EXPECTED:
        raise ValueError("different reference")
    result = staircase.lineage(binary)
    result["schema"] = "mixed-1"
    result["primary"] = EXPECTED
    result["scripts"]["mixed.py"] = audit.digest(Path(__file__))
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
        for graph, toll in product(INPUTS, TOLLS):
            data = (
                ["file", campaign.physical(source, graph)]
                if graph in staircase.REAL
                else [graph]
            )
            try:
                campaign.check_space(out.parent)
                call = resident.worker([exe, "probe", f"mixed-{toll}", *data])
            except (ValueError, OSError) as error:
                call = dict(error=str(error))
            save(dict(graph=graph, toll=toll, call=call))
            print(graph, toll, call.get("error", "ok"), flush=True)
        check()
        save(dict(finish=campaign.now()))


def verify(call, toll, reference, prices):
    if not 0 < call["peak"] < audit.RSS or not 0 < call["footprint"] < audit.RSS:
        raise ValueError("invalid peak")
    if not 0 <= call["group_rss"] < audit.RSS:
        raise ValueError("invalid group observation")
    r = call["counters"]
    n = r["input"]["rows"]
    if reference["input"] != r["input"] or reference["terms"] != r["terms"]:
        raise ValueError("reference mismatch")
    if r["probe"]["decoded"] != 18 or "omitted" in r["cache"]:
        raise ValueError("incomplete packet")
    if any(r[perm]["decoded"] != n for perm in staircase.ORDERS):
        raise ValueError("incomplete order")
    plan = r["split"]
    k, left = plan["chains"], plan["points"]
    if plan["toll"] != toll or toll * k + left > n or plan["phases"] > n:
        raise ValueError("invalid objective")
    costs = [0] + [r["costs"][f"h{i}"] for i in range(1, toll + 1)]
    if costs[1] != reference["cover"]["chains"] or costs[-1] != toll * k + left:
        raise ValueError("wrong endpoints")
    slopes = [b - a for a, b in zip(costs, costs[1:])]
    if slopes != sorted(slopes, reverse=True) or slopes[-1] != k:
        raise ValueError("nonconcave prices or inconsistent tie")
    if any(val != prices.setdefault(i, val) for i, val in enumerate(costs)):
        raise ValueError("changed lower prices")
    image, terms, route, directory = (
        r[x] for x in ("image", "terms", "routing", "directory")
    )
    paths = {x: image[x] - terms[x] - route[x] - directory[x] for x in image}
    if min(paths.values()) < 0 or paths["replicas"] or paths["framing"] != 16 + 19 * 17:
        raise ValueError("path inventory")
    if directory["framing"] not in {34 * j for j in range(5)} or directory["replicas"]:
        raise ValueError("point directory inventory")
    if not left:
        if total(route) or total(directory):
            raise ValueError("unneeded residual")
    elif (
        route["payload"] != ((left * (left - 1).bit_length() + 63) // 64) * 8
        or route["framing"] != 68
    ):
        raise ValueError("permutation width")
    return paths


def inspect(out, meta, details):
    first, *body, last = map(json.loads, out.read_text().splitlines())
    if first["meta"] != meta or not last["finish"]:
        raise ValueError("lineage")
    _, *frozen, _ = map(json.loads, PRIMARY.read_text().splitlines())
    refs = {(x["graph"], x["arm"]): x["call"]["counters"] for x in frozen}
    prices = {}
    records = Counter()
    if details:
        print(
            "graph toll n k r phases image terms paths routing replicas directory opening probe "
            "small large spo pos peak"
        )
    for entry, key in zip(body, product(INPUTS, TOLLS), strict=True):
        graph, toll = key
        if (entry["graph"], entry["toll"]) != key:
            raise ValueError("missing or reordered call")
        call = entry["call"]
        if "error" in call:
            records["error"] += 1
            if details:
                print(graph, toll, "failure", call["error"])
            continue
        paths = verify(
            call, toll, refs[graph, "exact-sweep"], prices.setdefault(graph, {})
        )
        r = call["counters"]
        b = r["split"]
        records["success"] += 1
        for arm in ("exact-sweep", "guarded"):
            ref = refs[graph, arm]
            for name, x, y in [
                ("image", total(r["image"]), total(ref["image"])),
                ("probe", r["probe"]["reads"], ref["probe"]["reads"]),
            ]:
                effect = "less" if x < y else "equal" if x == y else "more"
                records[f"{arm}.{name}.{effect}"] += 1
        if details:
            print(
                graph,
                toll,
                r["input"]["rows"],
                b["chains"],
                b["points"],
                b["phases"],
                total(r["image"]),
                total(r["terms"]),
                total(paths),
                total(r["routing"]),
                r["routing"]["replicas"],
                total(r["directory"]),
                r["opening"]["reads"],
                r["probe"]["reads"],
                r["cache"]["small"],
                r["cache"]["large"],
                r["spo"]["reads"],
                r["pos"]["reads"],
                call["peak"],
            )
    print(dict(records), file=sys.stderr)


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
