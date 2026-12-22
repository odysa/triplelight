"""Check transfer ceilings, convex price responses and the independent archived controls."""
import argparse
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import frame_transfer
from reset_coupled_check import check as independent_check
from run_calls import RANKS
from run_calls_check import SOURCES, check as calls_check
from run_price import INDEPENDENT, TRIALS, credit, maximize
from run_price_worker import CAPS, PROTOCOL
from stream_certificate import require
from wd_cut_check import MEMORY, ROOT, SOURCES as BASE, load


CODE = {
    **{k: v for k, v in SOURCES.items() if k not in {"sweep_strict.py", "carry_cuts.py"}},
    "wd_cut_worker.py": BASE["wd_cut_worker.py"],
    "run_price.py": "0c659fecf2075716e482592e58e08dd06c2c3f1de8591339f77d9730936ac41a",
    "run_price_worker.py": "87a33d7b604b1ac0455371e44e0c37302af0ff3c4cc985c53a1d790d18491d35",
}
COMMITMENT = "f3f6d9a2332cca34d11346dd25337833f0c4c59be0bef0fa25e533ef2d252ac8"


def hull(points, volume):
    """The supremum of affine rewards has nondecreasing secants and bounded intercepts."""
    ordered = sorted(points)
    last = None
    for (x, y), (z, w) in zip(ordered, ordered[1:]):
        margin = (w-y)/(z-x)
        require(0 <= y-margin*x <= volume and (last is None or last <= margin),
                "invalid price envelope")
        last = margin


def ceilings(panel, fixed):
    volume = panel["stats"]["displacement"]
    result = {}
    for name, credit_count in fixed.items():
        bounds = []
        for t in range(3):
            choices = [(volume, None)]
            for c, a, b, *values in panel["scores"]:
                if str(c) == name:
                    u = Fraction(values[t], 2*b)+Fraction(c*a*credit_count, b)
                    choices.append((int(u), [a, b]))
            bounds.append(list(min(choices, key=lambda x: x[0])))
        result[name] = bounds
    return result


def panel_check(panel, earlier):
    require(panel["journal"] == earlier["journal"] and panel["rows"] == earlier["rows"],
            "changed journal")
    stats = panel["stats"]
    n = stats["references"]
    count = stats["candidates"]
    require(all(type(v) is int and v >= 0 for v in stats.values())
            and 1 <= stats["starts"] <= count <= n <= (panel["rows"]+255)//256
            and 5*n <= stats["displacement"] <= (6171-22)*n
            and count <= stats["fresh"] <= stats["sizes"] <= RANKS*count
            and stats.get("inconsistent", 0)+stats.get("too_large", 0) <= count,
            "invalid search coverage")
    points = {(c, t): [] for c in INDEPENDENT for t in range(3)}
    previous = {}
    for trial, item in zip(TRIALS, panel["scores"], strict=True):
        c, a, b, *values = item
        require((c, a, b) == trial and len(values) == 3
                and all(type(v) is int for v in values)
                and 0 <= values[0] <= values[1] <= values[2], "wrong price or arm order")
        for t, score in enumerate(values):
            term = (a, b, t)
            require(term not in previous or score <= previous[term], "cost increased reward")
            points[c, t].append((Fraction(a, b), Fraction(score, 2*b)))
            previous[term] = score
    for terms in points.values():
        hull(terms, stats["displacement"])
    zero = {str(c): 0 for c in INDEPENDENT}
    require(panel["zero"] == ceilings(panel, zero), "wrong uncredited ceiling")
    for cap, item, old in zip(CAPS, panel["caps"], earlier["caps"], strict=True):
        fixed = item["fixed"]
        require(item["cap"] == old["cap"] == cap and item["active"] == old["active"]
                and fixed.keys() == zero.keys()
                and all(type(v) is int and 0 <= v <= item["ceiling"] <= old["separate_extra"]
                        for v in fixed.values()), "wrong primary credit")
        require(item["upper"] == ceilings(panel, fixed), "wrong credited ceiling")


def public(panel):
    source = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
    words, _, _, journal = frame_transfer.load(source, panel["rows"])
    actual = maximize(words, panel["rows"])
    require(panel["journal"] == journal and all(panel[k] == v for k, v in actual.items()),
            "changed synthetic scores")
    for row in panel["caps"]:
        values = credit(words, row["cap"], INDEPENDENT)
        require(all(row[k] == v for k, v in values.items()), "changed synthetic credits")


def independent(panel, bounds):
    old = load(ROOT/"sweep.json")
    fixed = load(ROOT/"cut.json")["fixed"]
    prior = load(ROOT/"reset.json")["priced"]
    require(panel["stats"]["references"] == fixed["unpriced"]["references"] and
            panel["stats"]["displacement"] == fixed["inline"]["stored"]-fixed["unpriced"]["stored"]
            and panel["caps"][0]["ceiling"] == old["recoverable"], "different unpriced source")
    for c, a, b, single, _, _ in panel["scores"]:
        key = str(c)
        if (a, b) == INDEPENDENT[c]:
            require(single == -2*prior[key]["separate"], "changed independent reward")
            lower = old["robust"][key]["selection"]["saving"]
            require(bounds[key][0] == bounds[key][1] <= panel["caps"][0]["upper"][key][0][0]
                    and lower <= panel["zero"][key][0][0], "violates archived witness")


def validate(doc):
    require(doc["status"] == "checked" and doc["protocol"] == PROTOCOL
            and doc["sources"] == CODE, "unregistered worker")
    record = doc["resources"]
    require(0 < record["peak_rss"] <= MEMORY and 0 < record["wall_ns"] <= 1200*10**9
            and record["user"] > 0 and record["system"] >= 0, "resource limit")
    calls_check()
    earlier = load(ROOT/"run-calls.json")
    for name in ("main", "control"):
        panel_check(doc[name], earlier[name])
    public(doc["control"])
    independent(doc["main"], independent_check())
    return {entry["cap"]: {key: [n for n, _ in bounds] for key, bounds in entry["upper"].items()}
            for entry in doc["main"]["caps"]}


def check(compare=None):
    path = ROOT/"run-prices.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "changed receipt")
    summary = validate(doc)
    if compare:
        trial = load(compare)
        require(validate(trial) == summary and doc["control"] == trial["control"]
                and doc["main"] == trial["main"], "changed transfer results")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
