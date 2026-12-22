"""Audit the public price comparisons. Verifying the rank derivation also requires the private input."""
import argparse
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path

from carry_cuts import MAX_LABELS, MAX_TAPE
from frame_transfer import CAP
from stream_certificate import require
from wd_carry import Sweep, derive
from wd_cut_worker import LIMIT, MEMORY, PROTOCOL, trials
from wd_holdout import ROOT, evidence, wire


INITIAL = {
    "carry_cuts.py": "f661e8c1873aec7711d7a19109f1bc6bb27a78f99dbda6af8c7f65ddc2a45ed3",
    "wd_cut_worker.py": "3d5fc0a245e079c4d1bba5c880c73b72d5ac5de8e0f338de0ab7d41aeba345e5",
    "frame_transfer.py": "44459ee0623a6ef5124a8946823415221547046803863d3a45e77194a1480aa7",
}
SOURCES = {
    "carry_cuts.py": "2b9784f702f03dfcec7e506fe55639dd881093280f2aef29f92bc8e1f6ac6c48",
    "wd_cut_worker.py": "9071685b22f4fbe475e9612907dde80981b61431c9c1d8aed01b5c140b84c462",
    "frame_transfer.py": INITIAL["frame_transfer.py"],
}
FIRST = "562b0d413cb56f2339f3fdff5a04723db4a0bb36b39a6739c0b9792d91b02b9a"
COMPLETE = "21615c5c592266906aa900f44bc10d4b9f54b0657526fd3941eab2f06d7ee40f"


def exact(fixed, q):
    """Upper envelope of gains across the seven original layouts, ties included."""
    answer = {}
    for name, bill in fixed.items():
        lo, hi = 0, None
        x = 1000*bill["stored"]+q*bill["bytes"][1]
        y = q*bill["calls"][1]
        for other in fixed.values():
            base = 1000*other["stored"]+q*other["bytes"][1]
            slope = q*other["calls"][1]
            if slope > y:
                lo = max(lo, (x-base+slope-y-1)//(slope-y))
            elif slope < y:
                candidate = (base-x)//(y-slope)
                hi = candidate if hi is None else min(hi, candidate)
            elif x > base:
                hi = -1
        if hi is None or hi >= lo:
            answer[name] = [lo, hi]
    return answer


def inside(a, b):
    for name, (lo, hi) in a.items():
        if name not in b:
            return False
        left, right = b[name]
        if left > lo or (right is not None and (hi is None or hi > right)):
            return False
    return True


def prices(fixed, source, prior):
    model = Sweep(source["scans"], source["masks"])
    require(fixed.keys() == model.plans.keys(), "different layouts")
    for name, item in fixed.items():
        ref = source["scans"][name]
        require(item["stored"] == ref["stored"] and item["references"] == ref["references"]
                and item["bytes"] == [ref["primary"]+ref["donor"],
                                      ref["stored"]+ref["donor_once_per_descriptor"]]
                and item["calls"][0] == ref["ordered"]+ref["requests"],
                "separate control changed")
    for x, y in permutations(fixed, 2):
        gap = fixed[x]["calls"][1]-fixed[y]["calls"][1]
        lo, hi = model.calls(model.plans[x], model.plans[y])
        require(lo <= gap <= hi, "impossible primary difference")
    intervals = {}
    for rate in (100, 1000):
        result = exact(fixed, rate)
        old = prior["prices"][f"{rate}_full"]
        require(inside(old["certified"], result) and inside(result, old["outer"]),
                "exact crossings disagree with bounds")
        intervals[str(rate)] = result
    return intervals


def summarize(record):
    prior = derive()
    source = evidence(ROOT)["frames"]
    require(record["protocol"] == PROTOCOL and record["sources"] == SOURCES
            and record["journal"] == source["journal"] and record["rows"] == source["rows"]
            and record["status"] == "checked", "unregistered worker or capture")
    resources = record["resources"]
    require(0 < resources["peak_rss"] <= MEMORY and 0 < resources["wall_ns"] <= 1200*10**9
            and resources["user"] > 0 and resources["system"] >= 0, "worker outside budget")
    fixed = record["fixed"]
    intervals = prices(fixed, source, prior)
    active = record["active"]
    require(0 < active["components"] <= active["keys"] <= prior["overflow"]
            and active["keys"]*CAP < active["mass"] <= 2*prior["overflow"]*CAP
            and 0 < active["longest"] <= active["ranks"] <= sum(source["masks"].values()),
            "unbounded active region")
    outcomes = {}
    for row, (name, p) in zip(record["plans"], trials(), strict=True):
        require(row["arm"] == name and row["batch"] == p.batch, "different case")
        work = row["work"]
        require(1 <= work["reverse_peak"] <= min(p.bound, MAX_LABELS)
                and 1 <= work["forward_peak"] <= MAX_LABELS
                and 4*active["longest"] <= work["tape_bytes"] <= MAX_TAPE
                and 0 <= work["improvements"] <= min(work["differences"], active["components"])
                and work["differences"] <= active["ranks"], "bad witness statistics")
        for direction in ("forward", "reverse"):
            n = work[direction+"_trials"]
            require(active["ranks"] <= n <= 2*active["ranks"]*work[direction+"_peak"],
                    "bad proposal count")
        left, right = row["local"], row["optimum"]
        require(fixed[name]["references"] <= left["references"] <= right["references"]
                <= fixed["unpriced"]["references"] and fixed[name]["stored"] >= left["stored"]
                >= right["stored"] >= fixed["unpriced"]["stored"]
                and right["references"]-left["references"] == work["differences"],
                "optimum omitted a mandatory rank")
        require(p.batch != 1 or left == fixed[name], "single-key drift")
        require(all(len(bytes.fromhex(row[k+"_sha256"])) == 32 for k in ("local", "optimum"))
                and (row["local_sha256"] == row["optimum_sha256"]) == (work["differences"] == 0),
                "invalid choice commitments")
        first = p.charge(fixed[name])
        best = p.charge(right)
        require(first == row["prior_cost"] and p.charge(left) == row["local_cost"]
                and best == row["optimum_cost"] == row["local_cost"]-work["saving"]
                and best <= min(map(p.charge, fixed.values()))
                and work["saving"] >= 0 and (work["saving"] > 0) == bool(work["improvements"])
                and (p.c > 0 or work["saving"] == 0), "wrong optimum arithmetic")
        label = name+"_"+str(p.batch or "full")
        outcomes[label] = [first-best, work["saving"], work["differences"],
                           work["forward_peak"], work["reverse_peak"]]
    return dict(prices=intervals, outcomes=outcomes)


def load(path):
    require(path.stat().st_size <= LIMIT, "oversize evidence")
    return json.loads(path.read_bytes())


def refusal(first, retry):
    require(first["sources"] == INITIAL and first["status"] == "ValueError"
            and first["resources"]["peak_rss"] > MEMORY
            and all(first[k] == retry[k] for k in ("protocol", "journal", "rows", "active", "fixed"))
            and len(first["plans"]) == 1 and first["plans"] == retry["plans"][:1],
            "missing or conflicting first attempt")


def check(folder, fresh=None):
    original = folder/"cut-attempt.json"
    data = folder/"cut.json"
    first, complete = load(original), load(data)
    require(sha256(original.read_bytes()).hexdigest() == FIRST, "different first attempt")
    require(sha256(data.read_bytes()).hexdigest() == COMPLETE, "different final attempt")
    refusal(first, complete)
    summary = summarize(complete)
    require(wire(summary)+b"\n" == (folder/"cut-report.json").read_bytes(),
            "different cut summary")
    if fresh is not None:
        copy = load(fresh)
        require(summarize(copy) == summary and
                all(copy[k] == complete[k] for k in ("fixed", "active", "plans")),
                "different independent run")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    report = check(ROOT, args.compare)
    print("verified first memory refusal and", len(report["outcomes"]), "paired comparisons")
