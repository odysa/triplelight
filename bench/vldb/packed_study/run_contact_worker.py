"""Freeze primary-contact prices against a previously authenticated aggregated envelope."""
import argparse
from hashlib import sha256
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

import frame_transfer
from run_contact import audit, bounds
from run_price_check import CAPS, check, load, ROOT
from stream_certificate import require
from wd_cut_worker import LIMIT, MEMORY, peak, timeout
from wd_holdout import wire


PROTOCOL = "a42643f82ebd0dd101d5c77179efa39f4ef5f6d9"


def panel(path, before):
    rows = before["rows"]
    words, order, _, journal = frame_transfer.load(path, rows)
    del order
    require(before["journal"] == journal and peak() <= MEMORY, "journal or memory mismatch")
    report = audit(words, rows, CAPS)
    require(peak() <= MEMORY, "contact memory")
    credits = {entry["cap"]: entry["fixed"] for entry in before["caps"]}
    for cap, c, a, _, _, primary, *_ in report["additions"]:
        require(primary == 2*a*c*credits[cap][str(c)], "different primary credits")
    return dict(rows=rows, journal=journal, bounds=bounds(report, before), **report)


def collect(source, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("darwin", "linux"), "unsupported counters")
    begin = monotonic_ns()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    names = ("run_contact_worker.py", "run_contact.py", "run_pressure.py", "run_price_check.py",
             "run_price.py", "run_calls.py", "frame_transfer.py", "sweep_keys.py", "wd_cut_worker.py")
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in names}
    data = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            check()
            prior = load(ROOT/"run-prices.json")
            control = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
            data["control"] = panel(control, prior["control"])
            data["main"] = panel(source, prior["main"])
            data["status"] = "checked"
        except Exception as failure:
            data["status"] = type(failure).__name__
            raise
        finally:
            signal.alarm(0)
            final = resource.getrusage(resource.RUSAGE_SELF)
            data["resources"] = dict(peak_rss=peak(), wall_ns=monotonic_ns()-begin,
                                     user=final.ru_utime-usage.ru_utime,
                                     system=final.ru_stime-usage.ru_stime)
            encoded = wire(data)+b"\n"
            require(len(encoded) <= LIMIT, "oversized output")
            f.write(encoded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.frames, args.output)
    print("verified primary contacts and shared endpoints")
