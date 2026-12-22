"""Replay strict single- and multi-rank bounds without disclosing a rank or a donor."""
import argparse
from hashlib import sha256
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

from carry_cuts import invoice
import frame_transfer
from run_calls import LIMIT as DONOR_BYTES, audit
from stream_certificate import require
from sweep_check import check as prior_check
from wd_cut_check import load
from wd_cut_worker import LIMIT, MEMORY, peak, timeout
from wd_holdout import ROOT, wire


PROTOCOL = "4d39d54f30140425ce424daa7d559c585debe53a"
CAPS = (frame_transfer.CAP, frame_transfer.CAP-DONOR_BYTES)


def panel(path, old):
    rows = old["rows"]
    words, order, _, journal = frame_transfer.load(path, rows)
    del order
    require(journal == old["journal"] and peak() <= MEMORY, "input or memory mismatch")
    trials = []
    for cap in CAPS:
        stats = audit(words, rows, cap)
        require(peak() <= MEMORY, "active scan memory")
        base = invoice(words, bytearray(len(words)), cap)
        if cap == CAPS[0]:
            require(base == old["base"] and stats["active"] == old["active"]
                    and stats["single_calls"] == old["strict"]["calls"]["selection"]["saving"]
                    and stats["single_both"] == old["strict"]["both"]["selection"]["saving"],
                    "different independent contacts")
        require(peak() <= MEMORY, "control memory")
        trials.append(dict(cap=cap, base=base, **stats))
    return dict(rows=rows, journal=journal, caps=trials)


def control():
    known = load(ROOT/"sweep-controls.json")["synthetic-v5"]
    return panel(ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz", known)


def collect(path, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unsupported process counters")
    start = monotonic_ns()
    before = resource.getrusage(resource.RUSAGE_SELF)
    names = ("run_calls.py", "run_calls_worker.py", "sweep_keys.py", "sweep_strict.py",
             "carry_cuts.py", "frame_transfer.py")
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in names}
    doc = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            first = prior_check()
            doc["control"] = control()
            doc["main"] = panel(path, first)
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
            require(len(raw) <= LIMIT, "oversized output")
            f.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    collect(options.frames, options.output)
    print("verified bounded contacts")
