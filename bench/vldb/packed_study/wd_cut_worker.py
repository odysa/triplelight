"""Serial, read-only audit of the exact mixed-scan POS selector on one journal."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

from carry_cuts import Price, Trace, invoice, local, regions, solve
import frame_transfer
from frame_transfer import CAP, PRICES
import pos_stream
from stream_certificate import require
from wd_holdout import ROOT, evidence, verify, wire

LIMIT = 100 << 10
MEMORY = 120 << 20
PROTOCOL = "bfb4cd27b247cbae846a957d481d8b4e0598b5ff"
BATCHES = {
    "heavy": (1, 2, 7, None), "highcall": (1, None), "light": (1, None),
    "transfer": (None,), "light_transfer": (None,),
}


def trials():
    for key, batches in BATCHES.items():
        for h in batches:
            yield key, Price(*PRICES[key], h)


def original(words, name, scratch):
    if name == "inline":
        for i in range(len(words)):
            scratch[i] = 0
    elif name == "unpriced":
        for i, w in enumerate(words):
            scratch[i] = bool(w >> 45 & 16383)
    else:
        shift = 58+list(PRICES).index(name)
        for i, w in enumerate(words):
            scratch[i] = w >> shift & 1
    return scratch


class Scratch:
    """The loader's inverse permutation is complete. The arrival array can be overwritten."""
    def __init__(self, order):
        n = len(order)
        data = memoryview(order).cast("B")
        require(len(data) == 4*n, "unsupported scratch width")
        self.baseline = data[:n]
        self.candidate = data[n:2*n]
        self.trace = Trace(data[2*n:].cast("H"))


def backwards(words, choices):
    """With full retention, the first key of each rank owns that rank uniquely."""
    used = count = 0
    same = False
    for i in range(len(words)-1, -1, -1):
        word = words[i]
        w = 22 if choices[i] else word >> 23 & 8191
        if not same or word >> 36 & 255 or used+w > CAP:
            count += 1
            used = 0
        used += w
        same = bool(word >> 44 & 1)
    return count


def fixed(words, source, scratch):
    bills = {}
    for name, row in source["scans"].items():
        mask = original(words, name, scratch.baseline)
        bill = invoice(words, mask)
        check = backwards(words, mask)
        require(bill == dict(stored=row["stored"], references=row["references"],
                             bytes=[row["primary"]+row["donor"],
                                    row["stored"]+row["donor_once_per_descriptor"]],
                             calls=[row["ordered"]+row["requests"], check+row["references"]]),
                "changed fixed layout or primary calls")
        bills[name] = bill
    return bills


def plan(words, spans, arm, price, frozen, scratch):
    mask = local(words, price, scratch.candidate)
    cold = original(words, arm, scratch.baseline)
    require(all(not x or y for x, y in zip(cold, mask, strict=True)), "nonmonotone admission")
    if price.batch == 1:
        require(cold == mask, "different separate-scan selection")
    del cold
    start = invoice(words, mask)
    local_hash = sha256(mask).hexdigest()
    work = solve(words, spans, mask, price, tape=scratch.trace)
    result = invoice(words, mask)
    require(price.charge(start)-price.charge(result) == work["saving"],
            "inactive regions changed cost")
    return dict(arm=arm, batch=price.batch, local=start, optimum=result,
                local_sha256=local_hash, optimum_sha256=sha256(mask).hexdigest(),
                prior_cost=price.charge(frozen), local_cost=price.charge(start),
                optimum_cost=price.charge(result), work=work)


def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def replay(source, report, output, guarded=False):
    words, order, masks, journal = frame_transfer.load(source, report["rows"])
    require(journal == report["journal"] and {str(k): v for k, v in masks.items()} == report["masks"],
            "wrong transfer journal")
    scratch = Scratch(order)
    if guarded:
        require(peak() <= MEMORY, "inflation memory limit")
    output.update(journal=journal, rows=report["rows"])
    output["fixed"] = fixed(words, report, scratch)
    if guarded:
        require(peak() <= MEMORY, "fixed control memory limit")
    spans, active = regions(words)
    output["active"] = active
    output["plans"] = []
    for arm, price in trials():
        output["plans"].append(plan(words, spans, arm, price, output["fixed"][arm], scratch))
        if guarded:
            require(peak() <= MEMORY, "oracle memory limit")


def controls():
    root = ROOT.parent/"vldb-pos-journal-v1"
    for name in pos_stream.CONTROLS:
        folder = root/name
        n = json.loads((folder/"receipt.json").read_bytes())["snapshot"]["rows"]
        report = frame_transfer.reconstruct(folder/"frames.gz", n)
        frame_transfer.authenticate(report, folder/"receipt.json")
        result = {}
        replay(folder/"frames.gz", report, result)
        yield name, report, result


def timeout(*args):
    raise TimeoutError("audit deadline")


def collect(source, folder):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unregistered process counters")
    start = monotonic_ns()
    counters = resource.getrusage(resource.RUSAGE_SELF)
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest()
            for f in ("wd_cut_worker.py", "carry_cuts.py", "frame_transfer.py")}
    doc = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with folder.open("xb") as f:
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
    print("completed fixed placements and all registered prices")
