"""Registered structural panel for the isolated staircase index."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "head_pairs"))
import audit
import campaign
import resident

REAL = ("pilot-ontology", "pilot-citations", "pilot-compact", "pilot-expanded")
GENERATED = ("identity", "falling", "coupled", "square", "strip", "repeated", "shuffled")
ARMS = ("original", "guarded", "mirror", "pair-scan", "pair-sweep", "exact-scan", "exact-sweep")
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")


def lineage(binary):
    return dict(
        schema="staircase-1",
        exe=binary,
        scripts={
            x: audit.digest(HERE / x)
            for x in (
                "staircase.py", "head_pairs/audit.py", "head_pairs/campaign.py",
                "head_pairs/resident.py",
            )
        },
        input={x: audit.PANELS[x][0] for x in REAL},
    )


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
        for graph, arm in product(GENERATED + REAL, ARMS):
            data = ["file", campaign.physical(source, graph)] if graph in REAL else [graph]
            try:
                campaign.check_space(out.parent)
                call = resident.worker([exe, "probe", arm, *data])
            except (ValueError, OSError) as error:
                call = dict(error=str(error))
            save(dict(graph=graph, arm=arm, call=call))
            print(graph, arm, call.get("error", "ok"), flush=True)
        check()
        save(dict(finish=campaign.now()))


def total(image):
    return sum(image[x] for x in ("payload", "navigation", "framing", "replicas"))


def verify_call(graph, arm, call, group):
    if not 0 < call["peak"] < audit.RSS or not 0 < call["footprint"] < audit.RSS:
        raise ValueError("invalid peak")
    if not 0 <= call["group_rss"] < audit.RSS:
        raise ValueError("invalid group observation")
    row = call["counters"]
    n, s, d = [row["input"][x] for x in ("rows", "subjects", "labels")]
    if not (0 < s <= n and 0 < d <= n and n <= s * d):
        raise ValueError("dimensions")
    if any(other["input"] != row["input"] for other in group.values()):
        raise ValueError("inconsistent source or oracle")
    size, terms = row["image"], row["terms"]
    if any(terms[k] > size[k] for k in terms) or row["probe"]["decoded"] != 18:
        raise ValueError("term inventory or first-answer checks")
    scan = arm.endswith("scan")
    guarded = arm != "original"
    if guarded and any(r["terms"] != terms for k,r in group.items() if k != "original"):
        raise ValueError("different guarded term layouts")
    k = 0
    if arm not in ARMS[:3]:
        b = row["cover"]
        k = b["chains"]
        if not 0 < k <= n - b["filled"] or size["replicas"]:
            raise ValueError("invalid staircase cover")
        if arm.startswith("pair") and (k != n-b["filled"] or b["phases"]):
            raise ValueError("unexpected augmentation")
        if 3 * b["filled"] < 2 * (n - k):
            raise ValueError("insufficient saved links")
        if graph == "coupled" and k != (4097 if arm.startswith("pair") else 2):
            raise ValueError("counterexample")
        if graph == "identity" and k != 1 or graph == "falling" and k != n:
            raise ValueError("slope")
        if not scan and arm[:-5] + "scan" in group:
            old = group[arm[:-5] + "scan"]
            if old["cover"] != b or old["image"]["payload"] != size["payload"]:
                raise ValueError("activation changes cover")
            if size["framing"] - old["image"]["framing"] != 12 * 17:
                raise ValueError("unaccounted event columns")
    skipped = scan and 3 * k * (s+d) > 1<<24
    if skipped != (row.get("orders") == {"omitted": 1}):
        raise ValueError("wrong order admission")
    if (scan and k > 65536) != (row["cache"] == {"omitted": 1}):
        raise ValueError("wrong cache admission")
    if not skipped and any(row[order]["decoded"] != n for order in ORDERS):
        raise ValueError("incomplete sweep")
    if skipped and any(order in row for order in ORDERS):
        raise ValueError("inconsistent admission")
    return skipped


def inspect(out, meta, details):
    first,*body,last = map(json.loads, out.read_text().splitlines())
    if first["meta"] != meta or not last["finish"]:
        raise ValueError("lineage")
    records = Counter()
    by_graph = {}
    if details:
        print("graph arm n k image terms payload navigation framing replicas startup "
              "probe small large spo pos peak")
    for entry, key in zip(body, product(GENERATED + REAL, ARMS), strict=True):
        graph, arm = key
        if (entry["graph"], entry["arm"]) != key:
            raise ValueError("missing or reordered call")
        call = entry["call"]
        if "error" in call:
            records["error"] += 1
            if details:
                print(graph, arm, "failure", call["error"])
            continue
        group = by_graph.setdefault(graph, {})
        skip = verify_call(graph, arm, call, group)
        row = call["counters"]
        group[arm] = row
        records["success"] += 1
        records["orders_omitted" if skip else "orders_complete"] += 1
        records["cache_omitted" if "omitted" in row["cache"] else "cache_complete"] += 1
        if details:
            a, b = row["image"], row["terms"]
            print(graph, arm, row["input"]["rows"], row.get("cover", {}).get("chains", "-"),
                total(a), total(b), a["payload"] - b["payload"], a["navigation"] - b["navigation"],
                a["framing"] - b["framing"], a["replicas"], row["opening"]["reads"],
                row["probe"]["reads"], row["cache"].get("small", "-"), row["cache"].get("large", "-"),
                row.get("spo", {}).get("reads", "-"), row.get("pos", {}).get("reads", "-"), call["peak"])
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
