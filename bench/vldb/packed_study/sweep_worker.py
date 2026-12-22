"""Check strict and all-reset POS selection using a private journal or a public control."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

from carry_cuts import invoice
import frame_transfer
import pos_stream
from stream_certificate import require
import sweep_budget
from sweep_keys import active, charge, reductions
from sweep_strict import contacts, match
from wd_cut_worker import LIMIT, MEMORY, Scratch, original, peak, timeout
from wd_holdout import ROOT, evidence, verify, wire


PROTOCOL = "4807f0936db9cdb4f50b0c97d00c40c83710c467"
PRICES = (0, 64, 256)


def report(words, chosen, keys, base, call):
    bill = invoice(words, chosen)
    costs = charge(words, chosen, keys, call)
    for i, label in enumerate(("separate", "full")):
        delta = bill["bytes"][i]-base["bytes"][i] + call*(bill["calls"][i]-base["calls"][i])
        require(costs[label] == delta, "different reset debit")
    return dict(mask=sha256(chosen).hexdigest(), bill=bill, costs=costs)


def replay(source, prior, result, guarded=False):
    words, order, masks, journal = frame_transfer.load(source, prior["rows"])
    require(journal == prior["journal"] and {str(k): v for k, v in masks.items()} == prior["masks"],
            "different journal")
    result.update(journal=journal, rows=prior["rows"])
    scratch = Scratch(order)
    mask, votes = scratch.candidate, scratch.baseline
    base = invoice(words, original(words, "inline", mask))
    keys = active(words)
    gains = reductions(words, original(words, "unpriced", mask), keys, frame_transfer.CAP)
    max_active = sum(max(pair) for pair in gains.values())
    result.update(base=base, active=len(keys), overlap=sum(k.clipped for k in keys),
                  recoverable=max_active, max_allowance=max((k.ceiling for k in keys), default=0),
                  contact_bytes=contacts(words, keys, votes), strict={}, robust={})
    if guarded:
        require(peak() <= MEMORY, "active-key memory limit")
    for mode in ("calls", "both"):
        detail = match(words, keys, votes, mask, mode == "both")
        current = report(words, mask, keys, base, 0)
        require(current["bill"]["calls"] == base["calls"] and
                (mode == "calls" or not current["costs"]["adverse"]),
                "call or byte promise failed")
        result["strict"][mode] = dict(**current, selection=detail)
    for call in PRICES:
        gain, reserve = sweep_budget.local(words, mask, call)
        first = report(words, mask, keys, base, call)
        require(first["costs"]["adverse"] == 0 and first["costs"]["worst"] <= -reserve,
                "per-key guarantee failed")
        plan = sweep_budget.choose(words, mask, call, gain, reserve, call*max_active)
        final = report(words, mask, keys, base, call)
        require(-plan["residue"]-plan["extra"] <= final["costs"]["worst"] <= -plan["residue"]
                and base["stored"]-final["bill"]["stored"] == plan["saving"],
                "whole-sweep guarantee failed")
        result["robust"][str(call)] = dict(local=first, quota=final, selection=plan)
        if guarded:
            require(peak() <= MEMORY, "sweep memory limit")


def controls():
    root = ROOT.parent/"vldb-pos-journal-v1"
    for name in pos_stream.CONTROLS:
        folder = root/name
        n = json.loads((folder/"receipt.json").read_bytes())["snapshot"]["rows"]
        source = folder/"frames.gz"
        prior = frame_transfer.reconstruct(source, n)
        frame_transfer.authenticate(prior, folder/"receipt.json")
        doc = {}
        replay(source, prior, doc)
        yield name, doc


def collect(source, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unregistered process counters")
    start = monotonic_ns()
    counters = resource.getrusage(resource.RUSAGE_SELF)
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest()
            for f in ("sweep_worker.py", "sweep_budget.py", "sweep_keys.py", "sweep_strict.py",
                      "wd_cut_worker.py", "carry_cuts.py", "frame_transfer.py")}
    doc = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            verify(ROOT)
            replay(source, evidence(ROOT)["frames"], doc, guarded=True)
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
    print("verified two strict and six priced guarantees")
