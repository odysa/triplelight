"""Reconstruct and verify the complete public projection using only the standard library."""

import argparse
import csv
import importlib.abc
import importlib.util
from hashlib import sha256
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks import ARCHIVE, CASES, TYPED, read, need
from metrics import summary, tables
from plots import charts
from render import results

HERE = Path(__file__).resolve().parent

BASE = {
    "README.md",
    "checks.py",
    "metrics.py",
    "plots.py",
    "render.py",
    "verify.py",
    "verify.sh",
    "tests.py",
}
INPUTS = {"data/calls.tsv", "data/workers.tsv", "data/traces.tsv", "data/phases.tsv"}
GENERATED = {
    "RESULTS.md",
    "rust.svg",
    "http.svg",
    "budget.svg",
    "latency.tsv",
    "pairs.tsv",
    "accounting.tsv",
    "losses.tsv",
    "capacity.tsv",
    "service-pairs.tsv",
    "resources.tsv",
    "time-to-limit.tsv",
}
MEMBERS = BASE | INPUTS | GENERATED


def validate_files():
    path = HERE / "SHA256SUMS"
    need(path.is_file() and not path.is_symlink(), "missing seal")
    rows = path.read_text("ascii").splitlines()
    need(len(rows) == len(MEMBERS), "manifest size")
    for row, expected in zip(rows, sorted(MEMBERS), strict=True):
        pin, name = row.split("  ")
        file = HERE / name
        need(
            name == expected
            and file.is_file()
            and file.resolve() == file
            and sha256(file.read_bytes()).hexdigest() == pin,
            "file commitment",
        )
    for folder in (HERE, HERE / "data"):
        for file in folder.iterdir():
            if file == HERE / "data":
                continue
            need(
                str(file.relative_to(HERE)) in MEMBERS | {"SHA256SUMS"},
                "unrecognized packet member",
            )


def optional_source(folder):
    rows = "case\trows\n" + "".join(
        f"{letter}\t{size}\n"
        for letter, size in zip("TABD", CASES.values(), strict=True)
    )
    need(
        (folder / "answers.tsv").read_bytes() == rows.encode("ascii"),
        "reference cardinalities",
    )
    need(
        (folder / "answers.sha256").read_bytes() == (TYPED + "\n").encode("ascii"),
        "reference commitment",
    )


BRIDGE = "0a3cd1e456c2143ca1625de5fd5920a2c947ff54a0cace1cd2da58e915224391"
IDENTITY = "9871116e5676fdb53c843265f4a631607056b2fe7024790cc241c83dcaf25590"
STOCK = "f0f7df35b37fb916e8a0bae497b898bc5837f289b7f34579c706b36225ede92d"
PATCHES = {
    "E": "c5a3e7d8d5d284a94b32021e9f636f814498d3c578de73ee701556d8c4954372",
    "G": "b83a972320baef770f550afc66a49647ddc8f3b0c6a1736bed497874cd3ebd60",
}


def pinned(path, expected):
    need(path.is_file() and not path.is_symlink(), "regular file required")
    payload = path.read_bytes()
    need(sha256(payload).hexdigest() == expected, "source commitment")
    return payload


class Recovery(importlib.abc.SourceLoader):
    """Load only the exact bridge source bytes, bypassing any bytecode cache."""

    def __init__(self, path):
        self.path = path

    def get_filename(self, fullname):
        return str(self.path)

    def get_data(self, name):
        need(name == str(self.path), "bridge path")
        return pinned(self.path, BRIDGE)


def optional_producer(folder, stock=None):
    ident = json.loads(pinned(folder / "identity.json", IDENTITY))
    spec = importlib.util.spec_from_loader(
        "frozen_bridge", Recovery(folder / "verify.py")
    )
    age = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(age)
    recovered, increments, receipts, bridge, inputs = age.load(folder.parent)
    need(recovered == ident, "age source identity")
    trees, exported = age.reconstruct(ident, increments, bridge, inputs)
    age.audit(
        ident, receipts, bridge, trees, exported, age.read(folder / "failure.txt")
    )
    patches = {key: exported[key + ".diff"] for key in PATCHES}
    need(
        {k: sha256(v).hexdigest() for k, v in patches.items()} == PATCHES,
        "cumulative source recovery",
    )
    need(
        sha256(exported["G-to-E.diff"]).hexdigest()
        == "bcda21e48544802f965bec76b29e840a0a732cd7251cb818fe5f5f4e2d700ced",
        "selected incremental patch",
    )
    if stock is not None:
        overlay = inputs[3]
        for variant, patch in patches.items():
            source = overlay.apply(stock, patch, trees[variant])
            need(
                len(source) == 642
                and sha256(overlay.manifest(source)).hexdigest()
                == ident["variants"][variant]["source_sha256"],
                "archive overlay",
            )
            need(
                overlay.apply(source, patch, trees[variant], reverse=True) == stock,
                "archive reverse",
            )


def optional_archive(file):
    with file.open("rb") as f:
        need(sha256(f.read()).hexdigest() == ARCHIVE, "archive commitment")
        f.seek(0)
        stock = {}
        with tarfile.open(fileobj=f, mode="r:") as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                need(entry.isfile() and entry.name not in stock, "archive member")
                with archive.extractfile(entry) as fp:
                    stock[entry.name] = fp.read()
    inventory = "".join(
        f"{sha256(b).hexdigest()}  {name}\n" for name, b in sorted(stock.items())
    ).encode()
    need(
        len(stock) == 632 and sha256(inventory).hexdigest() == STOCK,
        "archive inventory",
    )
    return stock


def optional_prior(folders):
    """Relate the common counters without comparing unpaired elapsed times."""
    columns = "arms candidates fill_seeks edge_seeks order_seeks rows id_bytes id_peak_bytes fresh_bytes output_bytes".split()

    def project(r):
        return tuple(int(r[k]) for k in columns)

    table = read()
    cases = {
        (r["phase"], str(r["unit"])): r["arm"]
        for r in table["calls"]
        if r["sample"] == "trace"
    }
    paged = [r for r in table["traces"] if cases[r["phase"], str(r["unit"])] == "paged"]
    current = {project(r) for r in paged}
    need(len(current) == 1 and len(paged) == 34, "current counter set")
    for path, mode, pin in zip(
        folders,
        ("span", "sparse", "sparse"),
        (
            "d3755672fc3816ec88aee99eddf5744f43f7f7126d345e3f30c5782ad7698c0f",
            "064f26676c9f33af73f98ee98ceaecd9174ec5b957ca469e1e34442681e4b0c4",
            "14c2d8b4276f51db35e387d0970d8a84e22bf395a58dac874e01d07b2c65560c",
        ),
        strict=True,
    ):
        raw = pinned(path / "data/traces.tsv", pin)
        rows = [
            r
            for r in csv.DictReader(raw.decode("ascii").splitlines(), delimiter="\t")
            if r["mode"] == mode and r["decision"] == "accepted"
        ]
        need({project(r) for r in rows} == current, "prior shared probe mismatch")
    # The incumbent changes position across studies. Link only markers, never elapsed times.
    prior_calls = pinned(
        folders[2] / "data/calls.tsv",
        "769baf47d0ad04bc18a174ac1a5a74cab8594e83745e42259d5a7791e913ecda",
    )

    def index(calls, markers, arm):
        selected = {
            (c["phase"], str(c["unit"])): c
            for c in calls
            if c["arm"] == arm and c["case"] == "target" and c["sample"] == "trace"
        }
        profiles = {}
        for row in markers:
            c = selected.pop((row["phase"], str(row["unit"])), None)
            if c is not None:
                key = tuple(str(c[k]) for k in ("phase", "api", "block", "budget_mib"))
                need(
                    key not in profiles and c["status"] == "match",
                    "incumbent diagnostic",
                )
                profiles[key] = {k: str(v) for k, v in row.items() if k != "unit"}
        need(len(profiles) == 34 and not selected, "prior layout coverage")
        return profiles

    previous = index(
        csv.DictReader(prior_calls.decode("ascii").splitlines(), delimiter="\t"),
        rows,
        "gabow",
    )
    need(
        previous == index(table["calls"], paged, "paged"),
        "previous paged profile disagreement",
    )


def products(data):
    outputs = tables(data) | charts(data) | {"RESULTS.md": results(data)}
    need(set(outputs) == GENERATED, "output inventory")
    return outputs


def replay(source=None, out=None, producer=None, archive=None, prior=None):
    validate_files()
    if source:
        optional_source(source)
    stock = optional_archive(archive) if archive else None
    if producer:
        optional_producer(producer, stock)
    data = summary(read())
    if prior:
        optional_prior(prior)
    regenerated = products(data)
    for name, payload in regenerated.items():
        need((HERE / name).read_bytes() == payload, "regeneration mismatch " + name)
    if out:
        need(
            not out.resolve().is_relative_to(HERE), "choose a separate output directory"
        )
        out.mkdir(mode=0o700)
        for name, payload in regenerated.items():
            with (out / name).open("xb") as f:
                f.write(payload)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--summary", action="store_true")
    p.add_argument("--source", type=Path)
    p.add_argument("--producer", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--prior", type=Path, nargs=3, metavar=("BUDGET", "SPARSE", "BITS"))
    args = p.parse_args()
    data = replay(args.source, args.out, args.producer, args.archive, args.prior)
    if args.summary:
        print(json.dumps(data, sort_keys=True, indent=2, allow_nan=False))
    else:
        print(
            f"{data['assignments']} assigned, {data['matches']} matches, "
            f"{data['assignments'] - data['matches']} memory limits, {data['services']} services"
        )
        print(
            "Both enabled arms confirmed 12/12 per API at 1 MiB. All 16 timing cells, 8 contrasts, tables and charts reproduced."
        )


if __name__ == "__main__":
    main()
