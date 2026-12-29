"""Portable offline audit. The only optional inputs are prior public storage receipts."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics
import records
import tables


def audit(study, raw):
    records.check(study, raw)
    registered, checks, pairs = metrics.reduce(raw)
    data = {"registered": metrics.serialize(registered), "diagnostics": metrics.serialize(checks), "pairs": pairs}
    for name, content in data.items():
        records.require(sha256(content).hexdigest() == study["normalized"][name], name + " reduction drift")
    records.require(pairs.count(b"\n") == 45505, "pair count")
    result = tables.render(study, raw, registered, checks)
    records.require((records.ROOT / "RESULTS.md").read_bytes() == result, "rendered table drift")
    return data


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prior", type=Path, help="also compare to the adjacent slim-directories-01 evidence")
    outputs = ap.add_mutually_exclusive_group()
    outputs.add_argument("--pairs", action="store_true", help="print all paired timing differences as TSV")
    outputs.add_argument("--registered", action="store_true", help="print registered metrics as JSON")
    outputs.add_argument("--diagnostics", action="store_true", help="print exploratory splits and all label deltas")
    args = ap.parse_args()
    records.check_files()
    study, raw = records.read()
    data = audit(study, raw)
    if args.prior is not None:
        records.check_prior(args.prior, study)
    for name, content in data.items():
        if getattr(args, name):
            sys.stdout.buffer.write(content)
            return
    print("Verified 36 services, 144 workers, 288 passes, 45,504 timings and 45,504 pairs.")
    print("Recorded reference agreements: 5,184 mini and 40,320 transformed counts.")
    print("The public audit checks anonymized receipts and tables. Decoding the answers requires private inputs.")
    if args.prior is not None:
        print("Prior image and HTTP hashes agree. The embedded helpers changed.")


if __name__ == "__main__":
    main()
