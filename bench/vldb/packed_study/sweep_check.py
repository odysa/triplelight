"""Reconcile strict and priced read controls against the public POS journal commitments."""
import argparse
from hashlib import sha256
from pathlib import Path

from stream_certificate import require
from sweep_budget import HIGHEST
from sweep_worker import PRICES, PROTOCOL
from wd_cut_check import MEMORY, ROOT, SOURCES, check as prior_check, load
from wd_holdout import evidence


CODE = {
    **SOURCES,
    "sweep_worker.py": "67edb6d943eb04f8c9641390abb4e161d23d5d8527f87cd4d87920faadc80233",
    "sweep_budget.py": "7e6ffd3b3ccd44300ae3d080eb2a2e6c9babc5e597371590fdd5f877f0dd0607",
    "sweep_strict.py": "288c5ee870ddbc208123accddd3c331f48c61b20f027487809cdb88d151c2a65",
    "sweep_keys.py": "e7a75d418e82067708096a77b40da753a7d7aedbea09b2894724209310a36e95",
}
SHA = "d711572eccdb3138fe7fad7c1f6026b0ba5dfcbb7a100bed78ba851c0238951e"


def service(row, base, call, prefixes, maximum):
    bill, contacts = row["bill"], row["costs"]
    gain = base["stored"]-bill["stored"]
    count = bill["references"]
    require(len(bytes.fromhex(row["mask"])) == 32 and
            0 <= 5*count <= gain <= HIGHEST*count and contacts["keys"] == prefixes,
            "invalid selection")
    for flag, key in enumerate(("separate", "full")):
        delta = bill["bytes"][flag]-base["bytes"][flag]
        increase = bill["calls"][flag]-base["calls"][flag]
        require(increase >= max(0, count-maximum)
                and contacts["best"] <= contacts[key] == delta+call*increase <= contacts["worst"],
                "endpoint outside reset envelope")
    require(contacts["adverse"] <= prefixes
            and contacts["loss"] >= max(0, contacts["worst"], contacts["peak"])
            and contacts["loss"] <= contacts["peak"]*contacts["adverse"]
            and (contacts["peak"] > 0) == (contacts["adverse"] > 0), "unexplained excess")
    return gain


def validate(doc):
    prior_check(ROOT)
    capture = evidence(ROOT)["frames"]
    prior = load(ROOT/"cut.json")
    require(doc["sources"] == CODE and doc["protocol"] == PROTOCOL and doc["status"] == "checked"
            and doc["journal"] == prior["journal"] and doc["rows"] == prior["rows"]
            and doc["active"] == prior["active"]["keys"]
            and 0 < doc["contact_bytes"] <= 8*prior["active"]["longest"]
            and 0 <= doc["overlap"] <= doc["active"], "inconsistent audit")
    resources = doc["resources"]
    require(0 < resources["peak_rss"] <= MEMORY and 0 < resources["wall_ns"] <= 1200*10**9
            and resources["user"] > 0 and resources["system"] >= 0, "worker over budget")
    base = doc["base"]
    maximum = doc["recoverable"]
    prefixes = capture["scans"]["inline"]["prefixes"]
    require(base == prior["fixed"]["inline"] and
            556 <= maximum <= base["calls"][0]-prefixes, "different read capacity")
    require(set(doc["strict"]) == {"both", "calls"}
            and set(doc["robust"]) == set(map(str, PRICES)), "incomplete sweep")
    for key, row in doc["strict"].items():
        saving = service(row, base, 0, prefixes, maximum)
        info = row["selection"]
        require(base["calls"] == row["bill"]["calls"]
                and (key == "calls" or not row["costs"]["adverse"])
                and saving == info["saving"] <= info["upper"]
                and (info["unresolved"] > 0 or saving == info["upper"])
                and info["selected"] == row["bill"]["references"] <= min(info["eligible"], 555),
                "strict admission failed")
    for call in PRICES:
        row = doc["robust"][str(call)]
        lo = service(row["local"], base, call, prefixes, maximum)
        hi = service(row["quota"], base, call, prefixes, maximum)
        details = row["selection"]
        extra, residual = call*maximum, details["residue"]
        cost = row["quota"]["costs"]
        require(not row["local"]["costs"]["adverse"]
                and row["local"]["costs"]["worst"] <= -details["reserve"]
                and details["reserve"] >= residual >= 0 and details["extra"] == extra
                and -residual-extra <= cost["worst"] <= -residual,
                "unsafe reset costs")
        require(lo <= details["prefix"] <= hi == details["saving"]
                <= details["safe_upper"] <= details["true_upper"]
                and details["safe_upper"]-details["prefix"] < HIGHEST
                and (extra or details["safe_upper"] == details["true_upper"]),
                "inconsistent budget bounds")


def check(compare=None):
    file = ROOT/"sweep.json"
    doc = load(file)
    require(sha256(file.read_bytes()).hexdigest() == SHA, "changed sweep record")
    validate(doc)
    if compare is not None:
        fresh = load(compare)
        validate(fresh)
        require(all(fresh[k] == doc[k] for k in doc if k not in {"system", "python", "resources"}),
                "different sweep reconstruction")
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    result = check(parser.parse_args().compare)
    print("verified two strict and six priced plans,", result["rows"], "rows")
