"""One read-only pass over the journal for the second integral storage audit."""
import argparse
from hashlib import sha256
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

from carry_cuts import regions
import frame_transfer
from reset_dual import Dual, components
from reset_integer_check import CODE as EARLIER, check as prior_check
from reset_integer_worker import budget, observed
from reset_whole import Common, observe, tighten
from stream_certificate import require
from sweep_budget import local
from sweep_keys import active
from wd_cut_check import load
from wd_cut_worker import LIMIT, Scratch, peak, timeout
from wd_holdout import ROOT, wire


PROTOCOL = "904fba3f01feee808f6a5bc280f13c9702532667"
BONUSES = (80, 143, 286, 571)


def price_pattern(words, spans, keys, scratch, prior, target, g):
    mask = scratch.candidate
    dual = Dual(**prior["price"])
    local(words, mask, dual.call)
    rule = Common(dual, g)
    try:
        active_value, work = components(words, spans, rule, mask, scratch.trace)
    except ValueError as error:
        if str(error) not in {"reverse limit", "forward limit", "forward frontier limit",
                              "witness tape limit"}:
            raise
        return dict(g=g, status=str(error))
    report = observe(words, mask, keys, dual.call)
    tested = dual.a*report["weight"] - dual.b*report["saved"] - rule.a*dual.call*report["calls"]
    require(tested == active_value+prior["fixed"], "inconsistent fixed reset charge")
    minimum = active_value+prior["inactive"]
    maximum = (-dual.b*target-minimum)//(g*dual.call)
    return dict(status="priced", g=g, score=minimum, ceiling=maximum, work=work,
                mask=sha256(mask).hexdigest(), **report)


def fill(words, keys, mask, base, price, allowance, incumbent):
    initial, reserve = local(words, mask, price.call)
    credit = reserve+allowance
    trial = tighten(words, mask, price, initial, credit, incumbent)
    observed(words, keys, mask, base, price.call, initial, credit, trial)
    if "actual" in trial:
        row = trial["actual"]
        require(row["costs"]["worst"] <= allowance-trial["remaining"],
                "invalid final debit")
        counts = observe(words, mask, keys, price.call)
        require(counts["weight"] == allowance-trial["remaining"]
                and counts["weight"]-price.call*counts["calls"] <= row["costs"]["worst"]
                and counts["saved"] == trial["candidate"], "invalid common schedule")
        trial["pattern"] = counts
    return trial


def replay(path, doc):
    brackets = prior_check()
    origin = load(ROOT/"sweep.json")
    prices = load(ROOT/"reset.json")
    earlier = load(ROOT/"integer.json")
    words, order, _, journal = frame_transfer.load(path, origin["rows"])
    require(journal == origin["journal"], "wrong journal")
    doc.update(rows=origin["rows"], journal=journal)
    spans, tally = regions(words)
    require(tally == prices["active"], "different components")
    keys = active(words)
    scratch = Scratch(order)
    base = origin["base"]
    budget()
    zero = Dual(**prices["priced"]["0"]["price"])
    doc["zero"] = fill(words, keys, scratch.candidate, base, zero, 0, brackets["0"][0])
    budget()
    prior = prices["priced"]["64"]
    price = Dual(**prior["price"])
    limit = earlier["allowance"]
    target = brackets["64"][0]+1
    require(BONUSES[0] == 1+(-price.b*target-prior["minimax"])//price.call,
            "different first bonus")
    doc["probes"] = []
    for g in BONUSES:
        if limit <= price.call:
            break
        result = price_pattern(words, spans, keys, scratch, prior, target, g)
        doc["probes"].append(result)
        budget()
        if result["status"] != "priced":
            break
        limit = min(limit, result["ceiling"]*price.call)
    doc["allowance"] = limit
    if limit < earlier["allowance"]:
        doc["outer"] = fill(words, keys, scratch.candidate, base, price, limit, target-1)
        budget()


def collect(path, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unsupported resource counters")
    start = monotonic_ns()
    before = resource.getrusage(resource.RUSAGE_SELF)
    names = (*EARLIER, "reset_integer_check.py", "reset_whole.py", "reset_whole_worker.py")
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
    print("verified whole-call prices")
