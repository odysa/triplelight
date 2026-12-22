"""Verify the two integral proof paths, enhanced-price probes and all declined searches."""
import argparse
from hashlib import sha256
from pathlib import Path

from carry_cuts import MAX_LABELS, MAX_TAPE
from reset_check import SOURCES, check as dual_check
from reset_integer import CAPACITY, STEPS, TRACE, TYPES
from reset_integer_worker import PROTOCOL, TARGETS
from stream_certificate import require
from sweep_check import service
from wd_cut_check import MEMORY, ROOT, load
from wd_holdout import wire


CODE = {
    **{k: v for k, v in SOURCES.items() if k != "reset_worker.py"},
    "reset_integer.py": "fe48c0d25f06b6192fe9604b26badf336872feba1a7e5d978fc761f82280d3e6",
    "reset_integer_worker.py": "21cab42d4a32caef2546095c71a8c0e5154358a3a66c4ef4f5e7d5ce9e32ff48",
}
COMMITMENT = "1b86605e8c33c115940393b3b473635c2f2b23e0ec2cd2dd5a71e494e14bb694"


def packing(phase, prior, first, expected, credit, target, bracket, restricted):
    price = prior["price"]
    a, b, c = price["a"], price["b"], price["call"]
    original = first["base"]["stored"]
    if restricted:
        initial = prior["first"]["bill"]
        available = -prior["first"]["costs"]["worst"]
        limit = -prior["minimax"]
    else:
        initial = expected["local"]["bill"]
        available = expected["selection"]["reserve"]+credit
        limit = -prior["separate"]+a*credit
    excess = limit-b*(target+1)
    require(phase["seed"] == original-initial["stored"] and phase["credit"] == available
            and phase["allowance"] == limit and phase["margin"] == excess
            and phase["incumbent"] == target, "incorrect residual budget")
    status = phase["status"]
    upper = max(target, limit//b)
    best = target
    require((status == "dual") == (excess < 0), "bad dual stop")
    if status not in {"dual", "type_limit"}:
        require(0 <= phase["types"] <= min(phase["items"], TYPES) and
                phase["fixed"] >= phase["seed"] and phase["capacity"] <= available,
                "inconsistent residual counts")
    if status == "type_limit":
        require(phase["types"] > TYPES, "false type stop")
    if status == "capacity_limit":
        require(phase["capacity"] > CAPACITY, "false capacity stop")
    if status == "forced_excess":
        require(phase["capacity"] < 0, "false forced stop")
        upper = target
    if status in {"solved", "transition_limit"}:
        require(0 <= phase["capacity"] <= CAPACITY
                and phase["steps"] == phase["chunks"]*(phase["capacity"]+1)
                and phase["tape"] == (phase["steps"]+7)//8
                and (status == "solved") == (phase["steps"] <= STEPS and phase["tape"] <= TRACE),
                "wrong transition or witness size")
    if status == "solved":
        candidate = phase["candidate"]
        row = phase["actual"]
        count = expected["local"]["costs"]["keys"]
        require(phase["fixed"] <= candidate <= limit//b
                and candidate == service(row, first["base"], c, count, first["recoverable"])
                and 0 <= phase["remaining"] <= phase["capacity"], "different recovered result")
        debit = row["costs"]["worst"]
        require(debit <= credit-phase["remaining"] and
                (not restricted or debit == -phase["remaining"]), "actual charge changed")
        upper = max(target, candidate)
        if debit <= 0:
            best = upper
    else:
        require(status in {"dual", "type_limit", "capacity_limit", "forced_excess",
                           "transition_limit"} and "actual" not in phase, "unknown solver result")
    require(upper == phase["upper"], "bad integer ceiling")
    top = bracket[1] if restricted else min(bracket[1], upper)
    require(bracket[0] <= best <= top, "infeasible bracket")
    return [best, top]


def validate(record):
    bounds = dual_check()
    first, prices = load(ROOT/"sweep.json"), load(ROOT/"reset.json")
    require(record["protocol"] == PROTOCOL and record["sources"] == CODE
            and record["status"] == "checked" and record["journal"] == first["journal"]
            and record["rows"] == first["rows"], "different worker")
    resources = record["resources"]
    require(0 < resources["peak_rss"] <= MEMORY and 0 < resources["wall_ns"] <= 1200*10**9
            and resources["user"] > 0 and resources["system"] >= 0, "worker outside budget")
    fixed = prices["priced"]
    bounds["0"] = packing(record["zero"], fixed["0"], first, first["robust"]["0"], 0,
                          bounds["0"][0], bounds["0"], False)
    prior = fixed["64"]
    previous = bounds["64"]
    branch = first["robust"]["64"]
    lower, high = packing(record["conditional"], prior, first, branch, 0, previous[0], previous, True)
    require(lower == record["lower"], "wrong incumbent")
    a, b = prior["price"]["a"], prior["price"]["b"]
    margin = -prior["minimax"]-b*(previous[0]+1)
    allowance = first["recoverable"]*64
    probes = iter(record["probes"])
    for z in TARGETS:
        if lower == high or allowance <= 64:
            break
        test = next(probes, None)
        g = 1+margin//z
        require(test is not None and test["g"] == g, "wrong enhanced price")
        if test["status"] != "priced":
            require(test["status"] in {"reverse limit", "forward limit", "forward frontier limit",
                                       "witness tape limit"}, "unregistered stop")
            break
        work = test["work"]
        sizes = prices["active"]
        require(0 < work["reverse_peak"] <= MAX_LABELS and 0 < work["forward_peak"] <= MAX_LABELS
                and 4*sizes["longest"] <= work["tape"] <= MAX_TAPE
                and len(bytes.fromhex(test["mask"])) == 32,
                "unbounded search")
        for direction in ("forward", "reverse"):
            require(sizes["ranks"] <= work[direction+"_trials"]
                    <= 2*sizes["ranks"]*work[direction+"_peak"], "inconsistent probe trials")
        amount = (a+g)*test["worst"] - b*test["saving"] - g*test["debit"]
        actual = test["score"]
        require(amount == actual+prior["fixed"]-prior["inactive"]
                and 0 <= test["debit"]-test["worst"] <= 64*first["recoverable"]
                and prior["minimax"]-g*64*first["recoverable"] <= actual <= prior["minimax"]
                and test["allowance"] == (-b*(lower+1)-actual)//g, "incorrect boosted certificate")
        allowance = min(allowance, test["allowance"])
    require(next(probes, None) is None and allowance == record["allowance"]
            and (lower < high) == ("outer" in record), "unexpected schedule")
    bounds["64"] = (packing(record["outer"], prior, first, branch, allowance, lower, previous, False)
                    if lower < high else [lower, high])
    return bounds


def check(compare=None):
    path = ROOT/"integer.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "different integer evidence")
    bounds = validate(doc)
    require(wire(bounds)+b"\n" == (ROOT/"integer-bounds.json").read_bytes(), "different bounds")
    if compare:
        fresh = load(compare)
        require(validate(fresh) == bounds and
                all(fresh[k] == doc[k] for k in doc if k not in {"system", "python", "resources"}),
                "different integer result")
    return bounds


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
