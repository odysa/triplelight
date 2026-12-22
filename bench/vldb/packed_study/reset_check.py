"""Check all published dual and conditional-witness identities without a private journal."""
import argparse
from hashlib import sha256
from math import gcd
from pathlib import Path

from carry_cuts import MAX_LABELS, MAX_TAPE
from reset_worker import PIN, PRICES
from stream_certificate import require
from sweep_check import CODE, check as prior_check, service
from wd_cut_check import MEMORY, ROOT, load
from wd_holdout import wire


SOURCES = {
    **{k: v for k, v in CODE.items() if k != "sweep_strict.py"},
    "reset_worker.py": "1068ca0d9136fb497422bf8c7be483bd0d2caf772773f150b5459b5f5f2a6cfe",
    "reset_dual.py": "9ec3d7adbd8734da943295f36c4ba0df042cae631fbe0f6b075e567409b044d6",
}
COMMITMENT = "c45f3c6c0182a07a7ac535eb69e2ddc4d4c99e87cb07c32c7c6520d5bd52066b"


def verify_case(row, c, reward, old, active):
    price, work = row["price"], row["work"]
    a, b = price["a"], price["b"]
    require(price["call"] == c and price["positive"] == reward and
            ((a == 1 and b == 0) if reward else (b > 0 and a >= 0 and gcd(a, b) == 1)),
            "wrong price domain")
    require(1 <= work["reverse_peak"] <= min(max(a*c, 1), MAX_LABELS)
            and 1 <= work["forward_peak"] <= MAX_LABELS
            and 4*active["longest"] <= work["tape"] <= MAX_TAPE, "bad search bound")
    for d in ("reverse", "forward"):
        require(active["ranks"] <= work[d+"_trials"] <= 2*active["ranks"]*work[d+"_peak"],
                "inconsistent proposal count")
    coarse = old["robust"][str(c)]
    base = old["base"]
    maximum = old["recoverable"]
    keys = coarse["local"]["costs"]["keys"]
    charge = row["first"]["costs"]["worst"]
    saved = service(row["first"], base, c, keys, maximum)
    n = row["first"]["bill"]["references"]-coarse["local"]["bill"]["references"]
    require(n >= 0 and a*charge-b*saved-reward*n == row["coupled"]+row["fixed"]
            and row["minimax"] == row["coupled"]+row["inactive"]
            and row["fixed"] >= row["inactive"]
            and row["separate"]-a*c*maximum <= row["minimax"] <= row["separate"],
            "incorrect active or relaxed debit")
    if reward:
        require(row["excluded"] == (row["minimax"] > -reward), "incorrect exclusion certificate")
        return
    require((-row["separate"])//b == coarse["selection"]["safe_upper"] and
            row["upper"] == (-row["minimax"])//b, "incorrect integer bound")
    lower = coarse["selection"]["saving"]
    require((charge <= 0) == ("witness" in row) == ("conditioned" in row),
            "missing conditional result")
    if charge <= 0:
        after, plan = row["witness"], row["conditioned"]
        actual = service(after, base, c, keys, maximum)
        require(saved <= plan["prefix"] <= plan["saving"] == actual <= plan["safe_upper"]
                <= row["upper"] and plan["extra"] == 0 and plan["reserve"] == -charge
                and after["costs"]["worst"] == -plan["residue"] <= 0,
                "conditional charge failed")
        lower = max(lower, actual)
    upper = min(row["upper"], coarse["selection"]["true_upper"])
    require(lower <= upper, "witness exceeds upper bound")
    return [lower, upper]


def validate(data):
    old = prior_check()
    require(data["sources"] == SOURCES and data["protocol"] == PIN and data["status"] == "checked"
            and data["journal"] == old["journal"] and data["rows"] == old["rows"]
            and data["active"] == load(ROOT/"cut.json")["active"], "unregistered source")
    resources = data["resources"]
    require(0 < resources["peak_rss"] <= MEMORY and 0 < resources["wall_ns"] <= 1200*10**9
            and resources["user"] > 0 and resources["system"] >= 0, "worker over budget")
    require(set(data["priced"]) == set(map(str, PRICES)), "missing price")
    result = {str(c): verify_case(data["priced"][str(c)], c, 0, old, data["active"])
              for c in PRICES}
    count = data["positive"]
    verify_case(count, 256, 112, old, data["active"])
    if count["excluded"]:
        point = old["base"]["stored"]-old["robust"]["256"]["local"]["bill"]["stored"]
        require(result["256"][0] == point, "contradictory exclusion")
        result["256"][1] = point
    return result


def check(compare=None):
    path = ROOT/"reset.json"
    data = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "different dual evidence")
    result = validate(data)
    require(wire(result)+b"\n" == (ROOT/"reset-bounds.json").read_bytes(), "different bracket")
    if compare:
        copy = load(compare)
        require(validate(copy) == result and data["priced"] == copy["priced"]
                and data["positive"] == copy["positive"], "different reconstruction")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
