"""Verify the immutable public projection. No network, database or private deployment required."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from checks import CASES, TYPED, read, need
from metrics import summary,tables
from plots import charts
from render import results

BASE = {"README.md","checks.py","metrics.py","plots.py","render.py","verify.py","tests.py"}
INPUTS = {"data/calls.tsv","data/workers.tsv","data/traces.tsv","data/reports.json"}
GENERATED = {"RESULTS.md","rust.svg","http.svg","budget.svg","latency.tsv","pairs.tsv","accounting.tsv"}
MEMBERS = BASE | INPUTS | GENERATED


def validate_files():
    path = HERE / "SHA256SUMS"
    need(path.is_file() and not path.is_symlink(), "missing seal")
    rows = path.read_text("ascii").splitlines()
    need(len(rows)==len(MEMBERS), "manifest size")
    for row, expected in zip(rows,sorted(MEMBERS),strict=True):
        pin,name = row.split("  ")
        file = HERE/name
        need(name==expected and file.is_file() and file.resolve()==file
             and sha256(file.read_bytes()).hexdigest()==pin, "file commitment")
    for folder in (HERE, HERE/"data"):
        for file in folder.iterdir():
            if file.name=="__pycache__" and file.is_dir() and not file.is_symlink():
                continue
            if file==HERE/"data":
                continue
            need(str(file.relative_to(HERE)) in MEMBERS|{"SHA256SUMS"}, "unrecognized packet member")


def optional_source(folder):
    rows = "case\trows\n" + "".join(f"{letter}\t{size}\n" for letter,size in zip("TABD",CASES.values(), strict=True))
    need((folder/"answers.tsv").read_bytes()==rows.encode("ascii"), "external cardinality mismatch")
    need((folder/"answers.sha256").read_bytes()==(TYPED+"\n").encode("ascii"), "external typed reference")


def products(data):
    outputs = tables(data) | charts(data) | {"RESULTS.md":results(data)}
    need(set(outputs)==GENERATED, "output inventory")
    return outputs


def replay(source=None, out=None):
    validate_files()
    if source:
        optional_source(source)
    data = summary(read())
    regenerated = products(data)
    for name, payload in regenerated.items():
        need((HERE/name).read_bytes()==payload, "regeneration mismatch " + name)
    if out:
        need(not out.resolve().is_relative_to(HERE), "choose a separate output directory")
        out.mkdir(mode=0o700)
        for name, payload in regenerated.items():
            with (out/name).open("xb") as f:
                f.write(payload)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--summary", action="store_true")
    p.add_argument("--source", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    data = replay(args.source,args.out)
    if args.summary:
        print(json.dumps(data, sort_keys=True, indent=2, allow_nan=False))
    else:
        print(f'{data["assignments"]} assigned, {data["matches"]} matches, '
              f'{data["assignments"]-data["matches"]} memory limits, {data["services"]} services')
        print("36 timing cells, 168 clock-specific contrasts, all tables and charts reproduced")


if __name__=="__main__":
    main()
