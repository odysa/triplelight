"""Verify published records, optionally also project directly from the sealed private run."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from receipt import HERE, DIAG, TIMED, cases, check, decode, encode, read, sha, validate
from tables import crosscheck, tables

PINS = {
    "diag.tsv": "9df4c288533e2823ee30f0b85e4ac8fb31413654cb38d315ee2a2b3c26d93007",
    "timed.tsv": "ca6ff932172c355e8f3fce311d9f874acab28840b0fa8e338499aac76a096ea1",
}


def records(source, roster):
    if source is None:
        return {name: read(HERE / name, pin) for name, pin in PINS.items()}
    from source import extract
    diag, timed, saved = extract(source, roster)
    validate(diag, timed, roster)
    crosscheck(timed, saved)
    blobs = {"diag.tsv": encode(DIAG, diag), "timed.tsv": encode(TIMED, timed)}
    check(all(sha(blobs[k]) == pin for k, pin in PINS.items()), "raw projection digest")
    return blobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="private directory holding round, review and deployment.json")
    parser.add_argument("--export", type=Path, help="fresh directory for the seven public tables, requires --source")
    args = parser.parse_args()
    check(not args.export or args.source, "export requires source")
    roster = cases()
    files = records(args.source, roster)
    diag = decode(DIAG, files["diag.tsv"])
    timed = decode(TIMED, files["timed.tsv"])
    validate(diag, timed, roster)
    files.update(tables(timed, roster))
    if args.export:
        args.export.mkdir(mode=0o700)
        for name, data in files.items():
            with (args.export / name).open("xb") as f:
                f.write(data)
    else:
        for name, data in files.items():
            check(read(HERE / name) == data, name + " differs")
    print("Holder replay" if args.source else "Public replay",
          "156 diagnostics, 624 timed workers, 2496 timed calls, 2652 matches, 7 tables")


if __name__ == "__main__":
    main()
