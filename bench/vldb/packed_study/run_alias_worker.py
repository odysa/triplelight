"""Aggregate hypothetical directory-only aliases without opening a store or emitting addresses."""
import argparse
from hashlib import sha256
from pathlib import Path
import resource
import signal
import sys
from time import monotonic_ns

import frame_transfer
from run_alias import bill, panel
from run_calls_check import CAPS, check as previous, load, ROOT
from stream_certificate import require
from wd_cut_worker import LIMIT, MEMORY, peak, timeout
from wd_holdout import wire


PROTOCOL = "0e94a89a3f6b3ee57a7f0a14f8bab3f05abeb19f"


def replay(source, prior):
    rows = prior["rows"]
    words, order, _, journal = frame_transfer.load(source, rows)
    del order
    require(journal == prior["journal"] and peak() <= MEMORY, "input or process memory")
    caps = []
    for cap, past in zip(CAPS, prior["caps"], strict=True):
        zero = bill(words, bytearray(len(words)), cap)
        base = past["base"]
        require(past["cap"] == cap and zero["stored_primary"] == base["stored"]
                and zero["primary_bytes"] == base["bytes"] and zero["primary_calls"] == base["calls"],
                "changed inline costs")
        require(peak() <= MEMORY, "inline memory")
        caps.append(panel(words, cap, base))
        require(peak() <= MEMORY, "matching memory")
    return dict(rows=rows, journal=journal, duplicate_directory_bytes=16*len(words), caps=caps)


def collect(source, output):
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(1200)
    require(sys.platform in ("darwin", "linux"), "unsupported counters")
    before = resource.getrusage(resource.RUSAGE_SELF)
    start = monotonic_ns()
    files = ("run_alias.py", "run_alias_worker.py", "frame_transfer.py", "run_calls_check.py",
             "wd_cut_worker.py", "sweep_keys.py", "sweep_strict.py")
    code = {f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in files}
    data = dict(protocol=PROTOCOL, sources=code, system=sys.platform, python=sys.version.split()[0])
    with output.open("xb") as f:
        try:
            previous()
            prior = load(ROOT/"run-calls.json")
            control = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
            data["control"] = replay(control, prior["control"])
            data["main"] = replay(source, prior["main"])
            data["status"] = "checked"
        except Exception as error:
            data["status"] = type(error).__name__
            raise
        finally:
            signal.alarm(0)
            after = resource.getrusage(resource.RUSAGE_SELF)
            data["resources"] = dict(peak_rss=peak(), wall_ns=monotonic_ns()-start,
                                     user=after.ru_utime-before.ru_utime,
                                     system=after.ru_stime-before.ru_stime)
            encoded = wire(data)+b"\n"
            require(len(encoded) <= LIMIT, "oversize alias report")
            f.write(encoded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.frames, args.output)
    print("verified alias placements and both inline controls")
