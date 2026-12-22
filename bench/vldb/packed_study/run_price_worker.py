"""Read one authenticated private frame journal and retain only priced aggregate bounds."""
import argparse
from hashlib import sha256
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

import frame_transfer
from run_calls_worker import CAPS
from run_price import INDEPENDENT, credit, maximize, upper
from stream_certificate import require
from sweep_check import check as prior_check
from wd_cut_check import load
from wd_cut_worker import LIMIT, MEMORY, peak, timeout
from wd_holdout import ROOT, wire


PROTOCOL = "bd687277b7f212ee69f8ab9726895921290fa3ba"


def panel(path, old):
    rows = old["rows"]
    words, order, _, journal = frame_transfer.load(path, rows)
    del order
    require(journal == old["journal"] and peak() <= MEMORY, "input or memory mismatch")
    caps = []
    for cap in CAPS:
        credits = credit(words, cap, INDEPENDENT)
        if cap == CAPS[0]:
            require(credits["active"] == old["active"]
                    and credits["ceiling"] == old["recoverable"], "different primary cuts")
        require(peak() <= MEMORY, "primary memory")
        caps.append(credits)
    result = maximize(words, rows)
    require(peak() <= MEMORY, "frontier memory")
    for entry in caps:
        entry["upper"] = upper(result, entry["fixed"])
    zero = upper(result, {str(c): 0 for c in INDEPENDENT})
    return dict(rows=rows, journal=journal, caps=caps, zero=zero, **result)


def control():
    known = load(ROOT/"sweep-controls.json")["synthetic-v5"]
    return panel(ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz", known)


def collect(path, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("linux", "darwin"), "unsupported process counters")
    start = monotonic_ns()
    before = resource.getrusage(resource.RUSAGE_SELF)
    names = ("run_price.py", "run_price_worker.py", "run_calls.py", "run_calls_worker.py",
             "sweep_keys.py", "wd_cut_worker.py", "frame_transfer.py")
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in names}
    doc = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            first = prior_check()
            doc["control"] = control()
            doc["main"] = panel(path, first)
            old = load(ROOT/"reset.json")["priced"]
            for c, a, b, score, _, _ in doc["main"]["scores"]:
                if INDEPENDENT[c] == (a, b):
                    require(score == -2*old[str(c)]["separate"], "independent price mismatch")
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
    print("checked independent, fresh and carried bounds")
