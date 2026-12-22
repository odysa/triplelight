"""Reconstruct grouping, answer identities and the complete caller-side capacity ledger."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import re
import sys

from acquire_model import CAPS, CASES, fixture, phases, prices
from acquire_release import check, load, same
from phase_collect import PROTOCOL

_search = sys.path.copy()
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
    from bank_phases import explain
finally:
    sys.path[:] = _search


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-acquire"
ARCHIVE = ROOT / "phase.json.gz"
CONTROL = "2ac77ba6f2323359746a5c9c19e72b6d10ad87dc4c30eef218c82e39f2ec6eff"
REGRESSION = {"two": ((1, 26), (15, 16)), "three": ((1, 39), (15, 16))}
MODES = ("copy", "vector", "forward", "aligned")


def controls():
    path = ROOT / "bank.json.gz"
    check(sha256(path.read_bytes()).hexdigest() == CONTROL, "changed geometry")
    return {(case, cap, mode): work for case, cap, mode, work in load(path)["native"]}


def expected():
    axis = tuple(accumulate(fixture()["lengths"], initial=0))
    prior = controls()
    for case, (demand, keep) in (CASES | REGRESSION).items():
        for cap in CAPS if case in CASES else (8383,):
            for arm in MODES:
                for step, span in enumerate(phases(demand, keep)):
                    work = prices(axis, cap, "copy" if arm == "copy" else "vector", step, span, keep)
                    work.update(case=case, arm=arm)
                    if not step and arm in ("forward", "aligned"):
                        details = explain(axis, (span[0], *keep, span[1]), cap, arm)
                        if case in CASES:
                            check(same(details, prior[case, cap, arm]), "changed partition proof")
                        count, volume, peak, extents = details["greedy"]
                        maximum = max((x[2] for x in extents), default=0)
                        table = max((x[3] for x in extents), default=0)
                        check(peak <= work["scratch"] and work["groups"] == details["groups"],
                              "capacity or submission count")
                        work.update(scalar=work["groups"]-details["vectors"],
                                    vector=details["vectors"], descriptors=details["descriptors"])
                    else:
                        count = 1
                        volume = maximum = work["scratch"]
                        table = 48 if arm == "vector" and not step else 16 if work["groups"] else 0
                        peak = maximum + table
                    yield (dict(allocations=count, volume=volume, peak=peak, maximum=maximum,
                                table=table), work)


def verify(observation, predicted):
    charge, measured = observation
    request, work = predicted
    check(same(measured, work), "read counters or output mismatch")
    check(set(charge) == set(request) | {"heap_peak", "heap_volume", "live"}
          and all(type(x) is int and x >= 0 for x in charge.values())
          and all(charge[k] == v for k, v in request.items()), "buffer charge mismatch")
    held = work["slot"] if not work["phase"] else 0
    check(charge["heap_peak"] >= held + charge["maximum"]
          and charge["heap_volume"] >= held + charge["volume"]
          and held <= charge["live"] <= charge["heap_peak"] <= charge["heap_volume"],
          "unfunded buffer")
    result = Counter({**charge, **{k: work[k] for k in (
        "scratch", "groups", "slot", "scalar", "vector", "descriptors", "into_slot", "copied",
        "requested", "transferred", "rows", "reused")}})
    result.update(cases=1, held=held, residual_live=charge["live"] - held,
                  residual_volume=charge["heap_volume"] - held - charge["volume"],
                  idle_heap=charge["heap_peak"] - held - charge["maximum"])
    return result


def summarize(data):
    check(set(data) == {"worker", "revision", "protocol", "index", "rows"}
          and data["protocol"] == PROTOCOL and re.fullmatch("[0-9a-f]{40}", data["revision"])
          and re.fullmatch("[0-9a-f]{64}", data["worker"]), "unregistered worker")
    check(same(data["index"], dict(table=16, sha=fixture()["sha"])), "changed V5 bytes")
    totals = defaultdict(Counter)
    pairs = defaultdict(dict)
    for entry, predicted in zip(data["rows"], expected(), strict=True):
        metrics = verify(entry, predicted)
        work = entry[1]
        mode, cap = work["arm"], work["cap"]
        case = work["case"]
        family = "registered" if case in CASES else "adversarial"
        kind = "replay" if work["phase"] else "acquire"
        for name in ("all", f"{family}_{mode}_{kind}", f"{family}_{cap}_{mode}_{kind}"):
            totals[name].update(metrics)
        pairs[family, case, cap, work["phase"]][mode] = metrics
    for (family, _, _, phase), rows in pairs.items():
        for before, after in (("copy", "vector"), ("vector", "forward"), ("forward", "aligned")):
            a, b = rows[before], rows[after]
            label = f"{family}_{before}_{after}_{'replay' if phase else 'acquire'}"
            for metric in ("heap_peak", "heap_volume", "peak", "volume", "allocations",
                           "descriptors", "vector"):
                direction = "higher" if b[metric] > a[metric] else "lower" if b[metric] < a[metric] else "same"
                totals[label][f"{metric}_{direction}"] += 1
    check(totals["all"]["cases"] == 1200, "incomplete matrix")
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=ARCHIVE)
    print(json.dumps(summarize(load(parser.parse_args().archive)), indent=2, sort_keys=True))
