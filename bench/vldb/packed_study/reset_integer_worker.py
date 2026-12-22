"""Bounded integer and enhanced-credit replay of the registered POS sweep."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

from carry_cuts import regions
import frame_transfer
from reset_check import check as dual_check
from reset_dual import Dual, Outside, components
from reset_integer import Boost, solve
from stream_certificate import require
from sweep_budget import local
from sweep_keys import active, charge
from sweep_worker import report
from wd_cut_check import load
from wd_cut_worker import LIMIT, MEMORY, Scratch, peak, timeout
from wd_holdout import ROOT, wire


PROTOCOL = "ea1be1b4684a12eae53661553100a4487f9f67f3"
TARGETS = (64, 32, 16, 8, 4, 2, 1)


def observed(words, keys, mask, base, price, seed, credit, trial):
    if trial["status"] != "solved":
        return
    result = report(words, mask, keys, base, price)
    require(base["stored"]-result["bill"]["stored"] == trial["candidate"]
            and seed == trial["seed"] and credit == trial["credit"], "unmatched integer plan")
    trial["actual"] = result


def complete(words, keys, mask, base, dual, allowance, target):
    seed, credit = local(words, mask, dual.call)
    trial = solve(words, mask, dual, seed, credit+allowance, target)
    observed(words, keys, mask, base, dual.call, seed, credit+allowance, trial)
    if "actual" in trial:
        worst = trial["actual"]["costs"]["worst"]
        require(worst <= allowance-trial["remaining"], "inconsistent surrogate")
    return trial


def fixed_active(words, spans, keys, scratch, base, dual, prior, target):
    mask = scratch.candidate
    local(words, mask, dual.call)
    value, work = components(words, spans, dual, mask, scratch.trace)
    require(value == prior["coupled"] and work == prior["work"]
            and sha256(mask).hexdigest() == prior["first"]["mask"], "different price minimizer")
    credit = -prior["first"]["costs"]["worst"]
    seed = base["stored"]-prior["first"]["bill"]["stored"]
    trial = solve(Outside(words, spans), mask, dual, seed, credit, target)
    observed(words, keys, mask, base, dual.call, seed, credit, trial)
    if "actual" in trial:
        require(trial["actual"]["costs"]["worst"] == -trial["remaining"],
                "incorrect conditioned debit")
    return trial


def boost_case(words, spans, keys, scratch, dual, prior, g):
    mask = scratch.candidate
    local(words, mask, dual.call)
    boost = Boost(dual, g)
    try:
        value, work = components(words, spans, boost, mask, scratch.trace)
    except ValueError as e:
        if str(e) not in ("reverse limit", "forward limit", "forward frontier limit", "witness tape limit"):
            raise
        return dict(g=g, status=str(e))
    worst = charge(words, mask, keys, dual.call)["worst"]
    saving = debit = 0
    for i, word in enumerate(words):
        if mask[i]:
            size = (word >> 23 & 8191)-22
            v = (word >> 45 & 16383)+dual.call-size
            saving += size
            debit += v + (word >> 36 & 255)*max(0, v)
    require((dual.a+g)*worst-dual.b*saving-g*debit == value+prior["fixed"],
            "different enhanced witness")
    return dict(g=g, status="priced", score=value+prior["inactive"], saving=saving,
                worst=worst, debit=debit, work=work, mask=sha256(mask).hexdigest())


def budget():
    require(peak() <= MEMORY, "integer audit memory")


def replay(source, doc):
    previous = dual_check()
    old = load(ROOT/"sweep.json")
    prices = load(ROOT/"reset.json")
    words, order, _, journal = frame_transfer.load(source, old["rows"])
    require(journal == old["journal"], "wrong input")
    spans, tally = regions(words)
    keys = active(words)
    require(tally == prices["active"], "different active regions")
    doc.update(rows=old["rows"], journal=journal)
    scratch = Scratch(order)
    base = old["base"]
    budget()
    zero = Dual(**prices["priced"]["0"]["price"])
    doc["zero"] = complete(words, keys, scratch.candidate, base, zero, 0, previous["0"][0])
    budget()
    prior = prices["priced"]["64"]
    dual = Dual(**prior["price"])
    original, high = previous["64"]
    fixed = fixed_active(words, spans, keys, scratch, base, dual, prior, original)
    doc["conditional"] = fixed
    budget()
    lower = max(original, fixed.get("candidate", 0))
    require(lower <= high, "impossible conditioned gain")
    margin = -prior["minimax"]-dual.b*(original+1)
    allowance = old["recoverable"]*64
    doc["probes"] = []
    for z in TARGETS:
        if lower == high or allowance <= 64:
            break
        g = 1+margin//z
        result = boost_case(words, spans, keys, scratch, dual, prior, g)
        doc["probes"].append(result)
        budget()
        if result["status"] != "priced":
            break
        bound = (-dual.b*(lower+1)-result["score"])//g
        allowance = min(allowance, bound)
        result["allowance"] = bound
    doc.update(lower=lower, allowance=allowance)
    if lower < high:
        doc["outer"] = complete(words, keys, scratch.candidate, base, dual, allowance, lower)
        budget()


def collect(source, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unregistered process counters")
    start = monotonic_ns()
    counters = resource.getrusage(resource.RUSAGE_SELF)
    names = ("reset_integer.py", "reset_integer_worker.py", "reset_dual.py", "sweep_keys.py",
             "sweep_budget.py", "sweep_worker.py", "wd_cut_worker.py", "carry_cuts.py",
             "frame_transfer.py")
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in names}
    doc = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            replay(source, doc)
            doc["status"] = "checked"
        except Exception as error:
            doc["status"] = type(error).__name__
            raise
        finally:
            signal.alarm(0)
            end = resource.getrusage(resource.RUSAGE_SELF)
            doc["resources"] = dict(peak_rss=peak(), wall_ns=monotonic_ns()-start,
                                    user=end.ru_utime-counters.ru_utime,
                                    system=end.ru_stime-counters.ru_stime)
            raw = wire(doc)+b"\n"
            require(len(raw) <= LIMIT, "oversize aggregate")
            f.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.frames, args.output)
    print("verified integer thresholds")
