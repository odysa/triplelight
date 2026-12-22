"""Check the fixed-pattern price bound and the contracted integral certificates."""
import argparse
from hashlib import sha256
from pathlib import Path

from carry_cuts import MAX_LABELS, MAX_TAPE
from reset_integer_check import CODE, check as prior_check, packing
from reset_whole_worker import BONUSES, PROTOCOL
from stream_certificate import require
from wd_cut_check import MEMORY, ROOT, load
from wd_holdout import wire


SOURCES = {
    **CODE,
    "reset_integer_check.py": "10d3cf721ff6cef1946f3bcbc1941d85dc08d6819cafbd1cad589d5bedd97e39",
    "reset_whole.py": "969458fc77d682eac3a18fe4323a89c2ba823c400b8884e2757d10374666067e",
    "reset_whole_worker.py": "cc3322a8929005266e3178fc6d2400a90669bf23e81c000f76343fa231ae286e",
}
COMMITMENT = "c6151a175192be73c05445875526dcd3fb89fda54b362f77774ce3e9766fe2f9"


def contracted(row, c, extra, bounds, prices, original, earlier):
    prior = prices["priced"][c]
    result = packing(row, prior, original, original["robust"][c], extra, bounds[0], bounds, False)
    if row["status"] not in {"dual", "type_limit"}:
        require(0 <= min(row["kept"], row["dropped"]) and
                row["before"] == row["items"]+row["kept"]+row["dropped"],
                "wrong free-copy multiplicity")
        if c == "0":
            old = earlier["zero"]
            require(old["status"] == "transition_limit" and old["types"] == row["types"]
                    and old["items"] == row["before"] and old["capacity"] >= row["capacity"]
                    and old["fixed"] <= row["fixed"], "wrong earlier stop")
    if row["status"] == "solved":
        trial, charges = row["pattern"], row["actual"]["costs"]
        cost = trial["weight"]-int(c)*trial["calls"]
        require(0 <= trial["calls"] <= original["recoverable"]
                and trial["saved"] == row["candidate"]
                and trial["weight"] == extra-row["remaining"]
                and charges["best"] <= cost <= charges["worst"], "wrong common-schedule costs")
    else:
        require("pattern" not in row, "unearned schedule")
    return result


def allowance(record, previous, prices, original, earlier):
    prior = prices["priced"]["64"]
    a, b = prior["price"]["a"], prior["price"]["b"]
    cap = original["recoverable"]
    sizes = prices["active"]
    target = previous[0]+1
    limit = earlier["allowance"]
    require(1+(-b*target-prior["minimax"])//64 == BONUSES[0], "incorrect initial bonus")
    probes = iter(record["probes"])
    for g in BONUSES:
        if limit <= 64:
            break
        test = next(probes, None)
        require(test is not None and test["g"] == g, "missing bonus")
        if test["status"] != "priced":
            require(test["status"] in {"reverse limit", "forward limit", "forward frontier limit",
                                       "witness tape limit"}, "unknown search failure")
            break
        work = test["work"]
        require(4*sizes["longest"] <= work["tape"] <= MAX_TAPE
                and len(bytes.fromhex(test["mask"])) == 32, "unbounded or missing tape")
        for direction in ("forward", "reverse"):
            peak = work[direction+"_peak"]
            require(0 < peak <= MAX_LABELS and
                    sizes["ranks"] <= work[direction+"_trials"] <= 2*sizes["ranks"]*peak,
                    "impossible oracle counts")
        value = test["score"]
        paid = (a+g)*64
        exact = a*test["weight"] - b*test["saved"] - paid*test["calls"]
        require(0 <= test["calls"] <= cap and exact == value+prior["fixed"]-prior["inactive"]
                and prior["separate"]-paid*cap <= value <= prior["minimax"]
                and test["ceiling"] == (-b*target-value)//(g*64), "invalid whole-call ceiling")
        limit = min(limit, 64*test["ceiling"])
    require(next(probes, None) is None and record["allowance"] == limit
            and (limit < earlier["allowance"]) == ("outer" in record), "incorrect stopping rule")
    return limit


def validate(record):
    brackets = prior_check()
    first, prices = load(ROOT/"sweep.json"), load(ROOT/"reset.json")
    old = load(ROOT/"integer.json")
    require(record["protocol"] == PROTOCOL and record["sources"] == SOURCES
            and record["status"] == "checked" and record["journal"] == first["journal"]
            and record["rows"] == first["rows"], "unexpected source")
    counters = record["resources"]
    require(0 < counters["peak_rss"] <= MEMORY and 0 < counters["wall_ns"] <= 1200*10**9
            and counters["user"] > 0 and counters["system"] >= 0, "resource limit")
    brackets["0"] = contracted(record["zero"], "0", 0, brackets["0"], prices, first, old)
    credit = allowance(record, brackets["64"], prices, first, old)
    if "outer" in record:
        brackets["64"] = contracted(record["outer"], "64", credit, brackets["64"],
                                   prices, first, old)
    return brackets


def check(compare=None):
    path = ROOT/"whole.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "changed whole-call evidence")
    brackets = validate(doc)
    require(wire(brackets)+b"\n" == (ROOT/"whole-bounds.json").read_bytes(), "wrong bounds")
    if compare:
        fresh = load(compare)
        require(validate(fresh) == brackets and
                all(fresh[k] == doc[k] for k in doc if k not in {"system", "python", "resources"}),
                "different whole-call replay")
    return brackets


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
