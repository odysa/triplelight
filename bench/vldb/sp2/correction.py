"""One-pass check on the original smallest graph, outside the paired timing study."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare import CASES, require
from runtime import Measured, Receipt, controls, storage
from trial import BINS, FLAGS, TIMEOUT, build, query_args, release


def check(folder, pin, scale, output):
    ledger = Receipt(scale, output)
    require(ledger.graph["scale"] == 10_000, "expected the first scale")
    frozen = release("main", folder, pin=pin)
    ledger.save("correction", release=frozen, flags=FLAGS, limits=vars(ledger.args(TIMEOUT)))
    with TemporaryDirectory(dir=scale) as work:
        store = Path(work) / "db"
        snapshot = build(ledger, folder, store, {}, engine="correction")
        with controls({}):
            args = query_args(ledger.graph["triples"], store, {})
            for mode, name in BINS.items():
                ledger.run(mode, folder / name, args, Measured, [("check", q) for q in CASES],
                           mode=mode, engine="correction")
        require(snapshot == {k: v["sha256"] for k, v in storage.store_files(store, 4).items()}, "store changed")
    require(frozen == release("main", folder, pin=pin), "release changed during check")
    ledger.save("complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("revision")
    parser.add_argument("scale", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.folder, args.revision, args.scale, args.output)
