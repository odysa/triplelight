"""Verify the two coupled whole-call prices and the resulting capacity on a frozen journal."""
import argparse
from hashlib import sha256
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

from carry_cuts import regions
import frame_transfer
from reset_coupled import Coupled, fewest_savings
from reset_dual import Dual, components
from reset_integer_worker import budget
from reset_whole import observe
from reset_whole_check import SOURCES, check as prior_check
from reset_whole_worker import BONUSES, Scratch, fill
from stream_certificate import require
from sweep_budget import local
from sweep_keys import active, charge
from wd_cut_check import load
from wd_cut_worker import LIMIT, peak, timeout
from wd_holdout import ROOT, wire


PROTOCOL = "c8fe2ba711e8e969b3d6a9cbf1ea96f325ceed69"


def evaluate(words, spans, keys, scratch, prior, target, g, fewest):
    tag = "fewest" if fewest else "common"
    mask = scratch.candidate
    price = Dual(**prior["price"])
    local(words, mask, price.call)
    rule = Coupled(price, g, fewest)
    try:
        value, work = components(words, spans, rule, mask, scratch.trace)
    except ValueError as error:
        if str(error) not in {"reverse limit", "forward limit", "forward frontier limit",
                              "witness tape limit"}:
            raise
        return dict(mode=tag, g=g, status=str(error))
    direct = observe(words, mask, keys, price.call)
    lowest = fewest_savings(words, mask, keys, price.call)
    calls = lowest if fewest else direct["calls"]
    worst = charge(words, mask, keys, price.call)["worst"]
    require(0 <= lowest <= direct["calls"] and
            0 <= direct["weight"]-worst <= price.call*lowest, "invalid whole-call charge")
    score = price.a*worst-price.b*direct["saved"]-g*price.call*calls
    require(value+prior["fixed"] == score, "different coupled score")
    minimum = value+prior["inactive"]
    ceiling = (-price.b*target-minimum)//(g*price.call)
    return dict(mode=tag, status="priced", g=g, score=minimum, ceiling=ceiling, worst=worst,
                lowest=lowest, mask=sha256(mask).hexdigest(), work=work, **direct)


def replay(path, doc):
    bounds = prior_check()
    first, prices = load(ROOT/"sweep.json"), load(ROOT/"reset.json")
    old = load(ROOT/"whole.json")
    words, order, _, journal = frame_transfer.load(path, first["rows"])
    require(journal == first["journal"], "journal changed")
    doc.update(rows=first["rows"], journal=journal)
    spans, counters = regions(words)
    require(counters == prices["active"], "active keys differ")
    keys = active(words)
    scratch = Scratch(order)
    budget()
    prior = prices["priced"]["64"]
    price = Dual(**prior["price"])
    target = bounds["64"][0]+1
    floor = {r["g"]: r["score"] for r in old["probes"]}
    limit = old["allowance"]
    doc["probes"] = []
    for g in BONUSES:
        if limit <= price.call:
            break
        stopped = False
        value = floor[g]
        for fewest in (False, True):
            trial = evaluate(words, spans, keys, scratch, prior, target, g, fewest)
            doc["probes"].append(trial)
            budget()
            if trial["status"] != "priced":
                stopped = True
                continue
            require(value <= trial["score"] <= prior["minimax"], "inconsistent price ordering")
            value = trial["score"]
            limit = min(limit, trial["ceiling"]*price.call)
        if stopped:
            break
    doc["allowance"] = limit
    if limit < old["allowance"]:
        doc["outer"] = fill(words, keys, scratch.candidate, first["base"], price, limit, target-1)
        budget()


def collect(path, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unsupported process counters")
    start = monotonic_ns()
    before = resource.getrusage(resource.RUSAGE_SELF)
    names = (*SOURCES, "reset_whole_check.py", "reset_coupled.py", "reset_coupled_worker.py")
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in names}
    doc = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            replay(path, doc)
            doc["status"] = "checked"
        except Exception as error:
            doc["status"] = type(error).__name__
            raise
        finally:
            signal.alarm(0)
            after = resource.getrusage(resource.RUSAGE_SELF)
            doc["resources"] = dict(peak_rss=peak(), wall_ns=monotonic_ns()-start,
                                    user=after.ru_utime-before.ru_utime,
                                    system=after.ru_stime-before.ru_stime)
            raw = wire(doc)+b"\n"
            require(len(raw) <= LIMIT, "oversized receipt")
            f.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.frames, args.output)
    print("verified coupled prices")
