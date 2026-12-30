"""Restore the Latin collector and the independent page oracle in a fresh directory."""

import argparse
from collections import Counter, defaultdict
import hashlib
import itertools
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNNER = "ee917606f470e060452a6dee128022b05a2a3c74c9e451f4f9d36aac60924b2c"
ORACLE = "1934a6673db782709d6980f98a7917fda4a9de4ae6e1743aa88175f4c3e7c307"
PAGES = "52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00"
BATCH = "89c9fedb967625ff96b88eba68730ded2c28d618098aa84ac40727843a413884"
EXTERNAL = {
    "cases.csv": "factor-pages-cross-01/results/cases.csv",
    "stock.json": "factor-pages-linux-01/evidence/inventory.json",
    "graph.json": "incidence-billion-01/feed/graph.json",
    **{
        f"driver/{n}": f"factor-pages-mac-01/measure/driver/{n}"
        for n in ("worker.py", "framed.py", "LICENSE")
    },
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path, expected=None, size=65536):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= size,
        path.name,
    )
    data = path.read_bytes()
    if expected is not None:
        require(hashlib.sha256(data).hexdigest() == expected, "changed " + path.name)
    return data


def sources(kind, results):
    folder = HERE / kind
    original = read(
        folder / "historical.sha256", RUNNER if kind == "collector" else ORACLE
    )
    files = {}
    for entry in original.decode("ascii").splitlines():
        code, name = entry.split("  ")
        if name == "README.md":
            continue
        if name in EXTERNAL:
            if results is None:
                continue
            data = read(results / EXTERNAL[name])
        elif name == "real.py":
            data = read(folder / "real.py.in") + b"\n\n"
        else:
            data = read(folder / name)
        require(
            name not in files and hashlib.sha256(data).hexdigest() == code,
            "wrong " + name,
        )
        files[name] = data
    if results is not None:
        if kind == "collector":
            files["SHA256SUMS"] = original
        else:
            files["SHA256SUMS"] = b"".join(
                line
                for line in original.splitlines(keepends=True)
                if not line.endswith(b"  README.md\n")
            )
    return files


def layout(results, dest, *, existing=False):
    require(
        not dest.is_relative_to(HERE) and not dest.is_relative_to(results),
        "stage in a fresh external directory",
    )
    read(
        results / "factor-pages-source-01/restore.py",
        "06edcee48ff3c3f1a17980a2d4a2fad2967284db2f55a358a2fd7e7d5b5279e6",
    )
    read(
        results / "factor-pages-source-01/sources.json",
        "820efa3d54783769972f458c8bd18ed9ffafd8258386dcde0b672d64436afcf6",
    )
    if existing:
        require(dest.is_dir() and not dest.is_symlink(), "missing stage")
    else:
        dest.mkdir(mode=0o700)
    expected = set()
    for kind, output in (("collector", "kit"), ("oracle", "oracle")):
        for name, data in sources(kind, results).items():
            file = dest / output / name
            expected.add(file)
            if existing:
                require(read(file) == data, "changed " + name)
            else:
                file.parent.mkdir(exist_ok=True, parents=True)
                with file.open("xb") as out:
                    out.write(data)
    actual = {x for x in dest.rglob("*") if x.is_symlink() or not x.is_dir()}
    require(actual == expected, "unexpected stage member")
    test(dest)


def schedule(kit):
    contract = runpy.run_path(str(kit / "contract.py"))
    batch = contract["batch"]("latin")
    wire = contract["wire"]
    require(hashlib.sha256(wire(batch)).hexdigest() == BATCH, "Latin schedule")
    groups = defaultdict(list)
    diagnostics = Counter()
    arms = {"suffix", "weighted", "inc_suffix", "inc_weighted"}
    for job in batch["slots"]:
        key = job["case"], job["api"]
        if job["phase"] == "diag":
            require(job["calls"] == 1 and job["cache"] == "natural", "diagnostic")
            diagnostics[key, job["arm"]] += 1
        else:
            require(
                job["calls"] == 4 and job["cache"] == "cold" and not job["warmup"],
                "timing",
            )
            groups[key, job["block"]].append(job["arm"])
    require(
        len(diagnostics) == len(groups) == 156 and set(diagnostics.values()) == {1},
        "slot count",
    )
    for pair in itertools.product(range(13), ("ids", "owned", "http")):
        rows = [groups[pair, i] for i in range(1, 5)]
        require(all(diagnostics[pair, a] == 1 for a in arms), "diagnostic coverage")
        require(all(set(row) == arms and len(row) == 4 for row in rows), "row coverage")
        require(
            all(set(column) == arms for column in zip(*rows, strict=True)),
            "position balance",
        )
        pairs = [edge for row in rows for edge in itertools.pairwise(row)]
        require(
            sorted(pairs) == sorted(itertools.permutations(arms, 2)),
            "predecessor balance",
        )
    return contract


def test(dest):
    py = [sys.executable, "-IBS", "-Werror"]
    kit = dest / "kit"
    design = subprocess.check_output([*py, kit / "panel.py", "--kit", RUNNER, "design"])
    require(
        design.decode("ascii").splitlines()[-1] == f"latin {BATCH} 780 2652",
        "wrong design",
    )
    schedule(kit)
    subprocess.run([*py, dest / "oracle/test_reference.py"], check=True)
    print(
        "Collector and oracle verified. All 39 timing quartets have balanced rotations."
    )


def pages(kit, source):
    read(kit / "SHA256SUMS", RUNNER)
    for line in (kit / "SHA256SUMS").read_text().splitlines():
        code, name = line.split("  ")
        read(kit / name, code)
    c = schedule(kit)
    data = json.loads(read(source, PAGES, 307200))
    cases = c["cases"]()
    wire = c["wire"]
    count = 0
    for row, ref in zip(cases, data, strict=True):
        require(
            (row["id"], int(row["offset"]), int(row["limit"]), int(row["total"]))
            == (ref["id"], ref["offset"], ref["limit"], ref["total"]),
            "oracle bounds",
        )
        orientation = int(row["orientation"])
        require([x["page_first"] for x in ref["pages"]] == [0, 1], "page roles")
        rows = ref["pages"][orientation]["rows"]
        for part in ref["pages"]:
            require(len(part["rows"]) == int(row["rows"]), "orientation cardinality")
            count += len(part["rows"])
        require(
            hashlib.sha256(wire(rows)).hexdigest() == row["order_sha256"]
            and hashlib.sha256(wire(sorted(rows))).hexdigest() == row["bag_sha256"],
            "page digest",
        )
    require(count == 2354, "row count")
    print(
        "Verified 13 exact page commitments and all 2,354 rows across both orientations."
    )


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest="command", required=True)
    cmd.add_parser("check").add_argument("--history", type=Path, metavar="RESULTS")
    for name in ("prepare", "verify"):
        pair = cmd.add_parser(name)
        pair.add_argument("results", type=Path)
        pair.add_argument("dest", type=Path)
    oracle = cmd.add_parser("pages")
    oracle.add_argument("kit", type=Path)
    oracle.add_argument("pages", type=Path)
    args = p.parse_args()
    if args.command == "pages":
        pages(args.kit.resolve(strict=True), args.pages)
    elif args.command in ("prepare", "verify"):
        require(not args.dest.is_symlink(), "use a direct stage path")
        layout(
            args.results.resolve(strict=True),
            args.dest.resolve(),
            existing=args.command == "verify",
        )
    elif args.history is not None:
        with tempfile.TemporaryDirectory() as tmp:
            layout(args.history.resolve(strict=True), Path(tmp).resolve() / "trial")
    else:
        sources("oracle", None)
        sources("collector", None)
        print(
            "Verified local collector and oracle sources. Use --history for the complete rosters."
        )


if __name__ == "__main__":
    main()
