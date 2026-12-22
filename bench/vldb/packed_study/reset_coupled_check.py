"""Validate the coupled minima, whole-call rounding and attainable storage bounds."""
import argparse
from hashlib import sha256
from pathlib import Path

from carry_cuts import MAX_LABELS, MAX_TAPE
from reset_coupled_worker import BONUSES, PROTOCOL
from reset_whole_check import SOURCES, check as prior_check, contracted
from stream_certificate import require
from wd_cut_check import MEMORY, ROOT, load
from wd_holdout import wire


CODE = {
    **SOURCES,
    "reset_whole_check.py": "19507445f0d6c22b496bdbf232fb7152bff1fb0dbcab54004a9d9f723e17518c",
    "reset_coupled.py": "ff139655016b00a559b263960278ef2b331a434478195d57a84fd0297b43495d",
    "reset_coupled_worker.py": "0ca20932d0d31f00bb845d7fd2a23a6a761b4c350ae844d929a9238c377e4efb",
}
COMMITMENT = "7b556a75fe784bb34a046552dae63c69db2e83e7fed676e7a4631b74089da0f3"


def pairwise(doc, prices, first, integer, fixed, target):
    prior = prices["priced"]["64"]
    a, b, cap = prior["price"]["a"], prior["price"]["b"], first["recoverable"]
    sizes = prices["active"]
    low = {r["g"]: r["score"] for r in fixed["probes"]}
    high = {r["g"]: r["score"] for r in integer["probes"]}
    limit = fixed["allowance"]
    probes = iter(doc["probes"])
    for g in BONUSES:
        if limit <= 64:
            break
        stopped = False
        baseline = low[g]
        for tag in ("common", "fewest"):
            test = next(probes, None)
            require(test is not None and test["mode"] == tag and test["g"] == g, "missing mode")
            if test["status"] != "priced":
                require(test["status"] in {"reverse limit", "forward limit",
                                           "forward frontier limit", "witness tape limit"},
                        "unknown search failure")
                stopped = True
                continue
            work = test["work"]
            require(4*sizes["longest"] <= work["tape"] <= MAX_TAPE
                    and len(bytes.fromhex(test["mask"])) == 32, "missing or excessive witness")
            for direction in ("forward", "reverse"):
                peak = work[direction+"_peak"]
                require(0 < peak <= MAX_LABELS and
                        sizes["ranks"] <= work[direction+"_trials"] <= 2*sizes["ranks"]*peak,
                        "inconsistent price work")
            value = test["score"]
            fewest, common = test["lowest"], test["calls"]
            count = fewest if tag == "fewest" else common
            direct = a*test["worst"]-b*test["saved"]-64*g*count
            require(0 <= fewest <= common <= cap and
                    0 <= test["weight"]-test["worst"] <= 64*fewest and
                    baseline <= value <= high.get(g, prior["minimax"]) and
                    direct == value+prior["fixed"]-prior["inactive"] and
                    test["ceiling"] == (-b*target-value)//(g*64), "invalid coupled result")
            baseline = value
            limit = min(limit, 64*test["ceiling"])
        if stopped:
            break
    require(next(probes, None) is None and limit == doc["allowance"] and
            (limit < fixed["allowance"]) == ("outer" in doc), "invalid stop")
    return limit


def validate(doc):
    bounds = prior_check()
    first, prices = load(ROOT/"sweep.json"), load(ROOT/"reset.json")
    integer, fixed = load(ROOT/"integer.json"), load(ROOT/"whole.json")
    require(doc["protocol"] == PROTOCOL and doc["sources"] == CODE and doc["status"] == "checked"
            and doc["rows"] == first["rows"] and doc["journal"] == first["journal"],
            "changed journal or worker")
    counters = doc["resources"]
    require(0 < counters["peak_rss"] <= MEMORY and 0 < counters["wall_ns"] <= 1200*10**9
            and counters["user"] > 0 and counters["system"] >= 0, "outside worker limits")
    limit = pairwise(doc, prices, first, integer, fixed, bounds["64"][0]+1)
    if "outer" in doc:
        bounds["64"] = contracted(doc["outer"], "64", limit, bounds["64"], prices, first, integer)
    return bounds


def check(compare=None):
    path = ROOT/"coupled.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "different coupled evidence")
    bounds = validate(doc)
    require(wire(bounds)+b"\n" == (ROOT/"coupled-bounds.json").read_bytes(), "different bounds")
    if compare:
        fresh = load(compare)
        require(validate(fresh) == bounds and
                all(fresh[k] == doc[k] for k in doc if k not in {"system", "python", "resources"}),
                "different coupled replay")
    return bounds


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
