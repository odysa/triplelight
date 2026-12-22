"""One fresh reset-aware price audit of an existing POS journal."""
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
import pos_stream
from reset_dual import Dual, Outside, components, separated, threshold
from stream_certificate import require
from sweep_budget import choose, local
from sweep_check import check as prior_receipts
from sweep_keys import active
from sweep_worker import PRICES, report
from wd_cut_worker import LIMIT, MEMORY, Scratch, peak, timeout
from wd_holdout import ROOT, wire


PIN = "eb08f47b55bac38340707b4dc9ceebd728cc8f39"


def one(words, pieces, keys, scratch, old, call, positive):
    mask = scratch.candidate
    start = old["robust"][str(call)]
    seed, reserve = local(words, mask, call)
    require(sha256(mask).hexdigest() == start["local"]["mask"] and
            reserve == start["selection"]["reserve"], "changed local candidate")
    if positive:
        dual = Dual(call, 1, 0, positive)
    else:
        dual, upper = threshold(words, call, seed, reserve)
        require(upper == start["selection"]["safe_upper"], "changed fractional price")
    separate, _ = separated(words, dual)
    if not positive:
        require((-separate)//dual.b == upper, "wrong tangent")
    outside = Outside(words, pieces)
    inactive, fixed = separated(outside, dual)
    coupled, work = components(words, pieces, dual, mask, scratch.trace)
    score = coupled+inactive
    require(separate-dual.a*call*old["recoverable"] <= score <= separate,
            "dual outside coarse primary envelope")
    first = report(words, mask, keys, old["base"], call)
    saving = old["base"]["stored"]-first["bill"]["stored"]
    budget = -first["costs"]["worst"]
    count = first["bill"]["references"]-start["local"]["bill"]["references"]
    require(-dual.a*budget-dual.b*saving-count*positive == coupled+fixed,
            "inconsistent active witness")
    answer = dict(price=vars(dual), separate=separate, inactive=inactive, fixed=fixed,
                  coupled=coupled, minimax=score, work=work, first=first)
    if positive:
        answer["excluded"] = score > -positive
    else:
        answer["upper"] = (-score)//dual.b
        if budget >= 0:
            result = choose(outside, mask, call, saving, budget, 0)
            witness = report(words, mask, keys, old["base"], call)
            require(result["saving"] == old["base"]["stored"]-witness["bill"]["stored"]
                    and witness["costs"]["worst"] == -result["residue"]
                    and result["saving"] <= answer["upper"], "inactive charge mismatch")
            answer.update(conditioned=result, witness=witness)
    return answer


def replay(source, old, doc, guarded=False):
    words, order, _, journal = frame_transfer.load(source, old["rows"])
    require(journal == old["journal"], "wrong journal")
    scratch = Scratch(order)
    spans, tally = regions(words)
    keys = active(words)
    require(len(keys) == old["active"], "wrong active intervals")
    doc.update(journal=journal, rows=old["rows"], active=tally, priced={})
    for c in PRICES:
        doc["priced"][str(c)] = one(words, spans, keys, scratch, old, c, 0)
        if guarded:
            require(peak() <= MEMORY, "price memory limit")
    doc["positive"] = one(words, spans, keys, scratch, old, 256, 112)
    if guarded:
        require(peak() <= MEMORY, "count memory limit")


def controls():
    first = json.loads((ROOT/"sweep-controls.json").read_bytes())
    base = ROOT.parent/"vldb-pos-journal-v1"
    for name in pos_stream.CONTROLS:
        doc = {}
        replay(base/name/"frames.gz", first[name], doc)
        yield name, doc


def collect(source, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unregistered process counters")
    start = monotonic_ns()
    counters = resource.getrusage(resource.RUSAGE_SELF)
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest()
            for f in ("reset_dual.py", "reset_worker.py", "sweep_worker.py", "sweep_budget.py",
                      "sweep_keys.py", "wd_cut_worker.py", "carry_cuts.py", "frame_transfer.py")}
    doc = dict(protocol=PIN, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            replay(source, prior_receipts(), doc, guarded=True)
            doc["status"] = "checked"
        except Exception as err:
            doc["status"] = type(err).__name__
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
    print("validated priced and count duals")
