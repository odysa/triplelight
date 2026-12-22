"""Check pressure budgets, credit losses, archived witnesses and the public control."""
import argparse
from hashlib import sha256
from itertools import product
from pathlib import Path

import frame_transfer
from run_contact import CALLS, TARGETS, audit
from run_contact_worker import PROTOCOL
from run_pressure import LONGEST, TRANSITIONS
from run_price_check import CAPS, CODE as PRIOR, check as previous
from stream_certificate import require
from wd_cut_check import MEMORY, ROOT, load


CODE = {
    **{k: v for k, v in PRIOR.items() if k not in {"run_price_worker.py", "run_calls_worker.py"}},
    "run_price_check.py": "da3ccdaeff954c43a41574bd1b2888685f672306918bafc66a6e6b9aced23f3d",
    "run_pressure.py": "4819c6fef29006a9da583213b9ee1939e0057b5e7e2b7342c5c72d504c571035",
    "run_contact.py": "9ca215be40ff658e64b787d8cdb62ca4334872c26945f516e58fc033dcbcc939",
    "run_contact_worker.py": "80afe9f9e37e5ae9010836c5dc92a102de14039035116ecd49a7f1601b7c634c",
}
COMMITMENT = "1eac9f17e8ce684b1e2025de75d46176e90aab1f9e8e04d62f681a3006bafd4f"


def coverage(stats, prior):
    saved = sum(row["fixed"][str(c)] for row in prior["caps"] for c in CALLS)
    require(all(type(v) is int and v >= 0 for v in stats.values())
            and 1 <= stats["keys"] <= stats["profiles"] <= stats["tests"] <= saved
            and stats["tests"]*len(CALLS) >= saved
            and stats["longest"] <= LONGEST
            and stats["tests"] <= stats["cells"] <= min(stats["tests"]*stats["longest"], TRANSITIONS)
            and stats["keys"] <= stats["private"] <= (prior["rows"]+255)//256
            and stats["stricter"] <= min(stats["tests"], stats["extra"])
            and bool(stats["stricter"]) == bool(stats["extra"]), "invalid coverage")


def panel_check(panel, prior):
    require(panel["journal"] == prior["journal"] and panel["rows"] == prior["rows"],
            "changed source")
    coverage(panel["stats"], prior)
    earlier = {e["cap"]: e for e in prior["caps"]}
    scores = {(c, a, b): parts for c, a, b, *parts in prior["scores"]}
    claims = panel["bounds"]
    require(claims.keys() == set(map(str, CAPS)), "missing primary cap")
    verified = {}
    geometry = {}
    for cap in CAPS:
        require(claims[str(cap)].keys() == set(map(str, CALLS)), "missing price")
        for c in CALLS:
            terms = claims[str(cap)][str(c)]
            require(len(terms) == 3 and all(len(values) == 4 for values in terms),
                    "missing arm or tier")
            for arm, values in enumerate(terms):
                raw = earlier[cap]["upper"][str(c)][arm][0]
                zero = prior["zero"][str(c)][arm][0]
                require(raw == values[0] and values == sorted(values, reverse=True)
                        and values[-1] >= zero, "invalid closed ceiling")
                verified[cap, c, arm] = [raw]*4
    trials = product(CAPS, TARGETS, range(3))
    for (cap, trial, arm), row in zip(trials, panel["additions"], strict=True):
        c, a, b = trial
        require(row[:5] == [cap, c, a, b, arm]
                and all(type(x) is int and x >= 0 for x in row), "missing score")
        primary, volume, overflow, linked, count, positive, bridges = row[5:]
        cuts = earlier[cap]["fixed"][str(c)]
        require(primary == 2*a*c*cuts and linked <= overflow <= volume <= primary,
                "invalid primary bonus")
        require(bridges < count <= min(earlier[cap]["active"], cuts, panel["stats"]["keys"])
                and positive <= count and bool(overflow) == bool(positive)
                and geometry.setdefault((cap, c), (count, bridges)) == (count, bridges),
                "inconsistent key geometry")
        base = scores[trial][arm]
        current = verified[cap, c, arm]
        for k in range(4):
            current[k] = min(current[k], (base+row[5+k])//(2*b))
    for (cap, c, arm), values in verified.items():
        require(values == claims[str(cap)][str(c)][arm], "incorrect intersection")


def validate(doc):
    require(doc["protocol"] == PROTOCOL and doc["status"] == "checked"
            and doc["sources"] == CODE, "unregistered worker")
    resources = doc["resources"]
    require(0 < resources["wall_ns"] <= 1200*10**9 and 0 < resources["peak_rss"] <= MEMORY
            and resources["user"] > 0 and resources["system"] >= 0, "worker limit")
    previous()
    prior = load(ROOT/"run-prices.json")
    for name in ("control", "main"):
        panel_check(doc[name], prior[name])
    control = doc["control"]
    path = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
    words, _, _, journal = frame_transfer.load(path, control["rows"])
    replay = audit(words, control["rows"], CAPS)
    require(journal == control["journal"] and all(control[k] == v for k, v in replay.items()),
            "different synthetic replay")
    attained = load(ROOT/"coupled-bounds.json")
    fallback = load(ROOT/"sweep.json")["robust"]
    bounds = doc["main"]["bounds"]
    for cap, prices in bounds.items():
        for call, values in prices.items():
            floor = (attained[call][0] if cap == str(CAPS[0])
                     else fallback[call]["selection"]["saving"])
            require(all(v[-1] >= floor for v in values), "contradicts archived solution")
    return bounds


def check(compare=None):
    path = ROOT/"run-contact.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "different receipt")
    limits = validate(doc)
    if compare:
        other = load(compare)
        require(validate(other) == limits and other["main"] == doc["main"]
                and other["control"] == doc["control"], "different reconstruction")
    return limits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
