"""A small CI cross-check or the complete generated corpus."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/"audit"))
from check import audit, require  # noqa: E402

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("exe", type=Path)
    cli.add_argument("--full", action="store_true")
    args = cli.parse_args()
    args.exe = args.exe.resolve(strict=True)
    args.fixtures = HERE/"graphs"
    args.verifier = HERE/"reader"
    args.extra = []
    packed = (HERE/"expected.json.gz").read_bytes()
    expected = json.loads(gzip.decompress(packed))
    cases = {(r["case"], r["k"]): r for r in expected["rows"]}
    require(expected["passed"] == expected["expected"] == len(cases) == 45
            and not expected["errors"], "wrong census")
    shapes = {"stars", "forward", "reverse", "dual-stars", "smallest"}
    prices = {"degree", "even", "odd", "local", "best", "sweep", "near-4", "fast-4"}
    blocked = Counter()
    for key, entry in cases.items():
        require(set(entry["layouts"]) == shapes, "missing layout")
        for shape, result in entry["layouts"].items():
            work = result["orientations"]
            require(set(work) == prices, "missing mode")
            require(work["local"]["wedges"] <= work["local"]["charge"], "unpaid work")
            for mode in ("near-4", "fast-4"):
                require(4*work[mode]["wedges"] <= 5*work[mode]["lower"], "uncertified plan")
            if any(v == 'refused' for v in result["strategies"].values()):
                blocked[(key, shape)] += 1
    print("Checked", len(cases)*len(shapes), "expected images")
    require(blocked == Counter([(("parity", 0), "smallest")]), "unexpected refusal set")
    if blocked:
        print("Refusals preserved", sorted(blocked))
    chosen = list(cases) if args.full else [("empty", 0), ("parity", 0), ("columns", 4)]
    with tempfile.TemporaryDirectory(prefix="rdf-check-") as d:
        args.root = Path(d)
        for name, k in chosen:
            actual = []
            audit(args, name, k, actual)
            require(actual == [cases[(name, k)]], f"replay differs for {name} {k}")
    print(f"Matched {len(chosen)} cases and {len(chosen)*len(shapes)} layouts")

if __name__ == "__main__":
    main()
