"""Verify this closed release. Optionally regenerate the tables into a fresh directory."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
from exposure import controls
from history import history_tables
from pairs import pairing_tables
from records import INDEX, ROOT, checked, decode, require
from tables import sweep_tables
from tests import probes

EXTRA = {"historical.tsv","historical_changes.tsv","layouts.tsv"}


def inventory():
    raw = (ROOT/"SHA256SUMS").read_text(encoding="ascii").splitlines()
    names = set()
    for line in raw:
        digest,name = line.split("  ")
        require(re.fullmatch(r"(?:evidence/)?[a-zA-Z][a-zA-Z0-9._-]*",name)
                and name not in names, "manifest path")
        checked(ROOT/name,digest)
        names.add(name)
    files = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
             if p.is_file() and p.name != "SHA256SUMS" and "__pycache__" not in p.parts}
    require(files == names, "inventory mismatch")
    return {name for name in names if name.endswith(".tsv")}


def replay(baseline=None):
    expected = inventory()
    data = decode()
    n = audit.verify(data)
    rejected = probes(data)
    campaign,roster,runs,_ = data
    files = sweep_tables(campaign,roster,runs)
    files.update(pairing_tables(runs,roster))
    files.update(controls(runs,roster))
    require(files.keys() == expected-EXTRA and EXTRA <= expected, "table inventory")
    if baseline is not None:
        files.update(history_tables(baseline,campaign,roster,runs))
    for name,payload in files.items():
        require((ROOT/name).read_bytes() == payload, "changed table "+name)
    result = dict(index=INDEX, assigned=n, rejected_mutations=rejected,
                  tables_rebuilt=len(files), historical_rebuilt=baseline is not None,
                  checksum_only=sorted(expected-files.keys()))
    return files,result


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--baseline",type=Path,help="older public bounded package")
    parser.add_argument("--rebuild",type=Path,help="fresh external directory for verified TSVs")
    args = parser.parse_args()
    tables,result = replay(args.baseline)
    if args.rebuild is not None:
        target = args.rebuild.resolve()
        require(not target.is_relative_to(ROOT), "choose an output outside this release")
        target.mkdir(mode=0o700)
        for name, payload in tables.items():
            with (target/name).open("xb") as file:
                file.write(payload)
    print(json.dumps(result,sort_keys=True))


if __name__ == "__main__":
    main()
