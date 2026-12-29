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


BRIDGE = "8707586799ef1705d5ce5739ad109f09b68b726cc7f7601cb25716268b9b12a9"
IDENTITY = "cc86cbb2f8411b82dc390e4449e85351106ec343fb05e4bbd574f35e1f029836"
STOCK = "f0f7df35b37fb916e8a0bae497b898bc5837f289b7f34579c706b36225ede92d"
PATCHES = {
    "K": "4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935",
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
        "frozen_bridge", Recovery(folder / "bridge.py")
    )
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    inputs = bridge.load(folder.parent)
    need(inputs[0] == ident, "bridge identity")
    trees, patches = bridge.reconstruct(*inputs)
    need(
        {variant: sha256(p).hexdigest() for variant, p in patches.items()} == PATCHES,
        "cumulative source recovery",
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


def optional_prior(folders, data):
    """Relate the common counters without comparing unpaired elapsed times."""
    columns = "arms candidates fill_seeks edge_seeks order_seeks rows id_bytes id_peak_bytes fresh_bytes output_bytes".split()

    def project(r):
        return tuple(int(r[k]) for k in columns)

    current = {project(r) for r in read()["traces"]}
    need(len(current) == 1, "current counter set")
    for path, mode, pin in zip(
        folders,
        ("span", "sparse"),
        (
            "d3755672fc3816ec88aee99eddf5744f43f7f7126d345e3f30c5782ad7698c0f",
            "064f26676c9f33af73f98ee98ceaecd9174ec5b957ca469e1e34442681e4b0c4",
        ),
        strict=True,
    ):
        raw = pinned(path / "data/traces.tsv", pin)
        rows = [
            r
            for r in csv.DictReader(raw.decode("ascii").splitlines(), delimiter="\t")
            if r["mode"] == mode and r["decision"] == "accepted"
        ]
        need({project(r) for r in rows} == current, "prior probe mismatch")
        if mode == "sparse":
            fields = (
                "component_peak_bytes",
                "scc_bytes",
                "stack_bytes",
                "active_peak",
                "depth_peak",
                "bucket_peak",
            )
            old = {tuple(int(r[k]) for k in fields) for r in rows}
            new = {
                (
                    p["component_peak"],
                    p["scc_bytes"],
                    p["stack_bytes"],
                    *(p["sparse"][k] for k in fields[-3:]),
                )
                for p in data["physical"]
                if p["arm"] == "lowlink"
            }
            need(old == new, "lowlink probe mismatch")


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
        optional_prior(prior, data)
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
    p.add_argument("--prior", type=Path, nargs=2, metavar=("BUDGET", "SPARSE"))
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
