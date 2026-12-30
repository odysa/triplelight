"""Verify staged receipts and reproduce every aggregate table offline."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from metadata import PINS, ROOT, checked, need
import prices
import receipts
import tables
import tests

MODULES = {"bounds.py","metadata.py","prices.py","project.py","receipts.py","tables.py",
           "tests.py","verify.py","verify.sh","README.md","BOUNDS.md"}


def files(ledger):
    names = MODULES | set(ledger) | {"evidence/reference.json"}
    for stage in PINS:
        names.update("evidence/"+stage+suffix for suffix in (".sha256",".json"))
    return names


def packaging(ledger):
    listing = (ROOT/"SHA256SUMS").read_text(encoding="ascii").splitlines()
    names = files(ledger)
    for line in listing:
        digest,name = line.split("  ")
        need(name in names,"unknown or repeated package component")
        names.remove(name)
        checked(ROOT/name,digest)
    need(not names,"missing package component")


def audit():
    stages,pins,reference = receipts.load()
    receipts.audit(stages,pins,reference)
    for d in stages.values():
        prices.verify(d)
    ledger = tables.build(stages,pins,reference)
    packaging(ledger)
    for name,data in ledger.items():
        need((ROOT/name).read_bytes() == data, "changed "+name)
    return ledger,tests.tests(stages,pins,reference)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rebuild",type=Path,help="fresh directory outside this release")
    args = ap.parse_args()
    ledger,result = audit()
    if args.rebuild:
        path = args.rebuild.resolve()
        need(not path.is_relative_to(ROOT),"use an external output directory")
        path.mkdir(mode=0o700)
        for name,data in ledger.items():
            with (path/name).open("xb") as f:
                f.write(data)
    print(json.dumps(dict(seals=PINS,rebuilt=len(ledger),checks=result),sort_keys=True))


if __name__ == "__main__":
    main()
