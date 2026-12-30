"""Restore the acquisition programs and prepare a disposable frozen build."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
COMMIT = "1a9cd0b158a0b0382cad68015453cb54fe16a257"
TREE = "05532428a7784a589dce15c719c1dff4d002b24a"
INVENTORY = "cc24d155494bba2a786c3697d8245b62b8fc5869f32db3fed11a097987af14b4"
PUBLIC = {
    "incidence-semantics-01/fixture.py": "5e57723fe7111156ec88ba158f9aa002df02d69b916e533627346f25d2b448b3",
    "incidence-semantics-01/wire.py": "bb677a35b7581146306f2e68a88b3443a341489dbb8c845343f95e213dbf0508",
    "incidence-semantics-01/streams.json": "f5ca4efa635112324faa05e7d61b7f552ef13301d967daab6ae2e1083645a30f",
    "incidence-billion-01/feed/graph.json": "4caa878aa210b6646ea15f329fc5373fa186128f57670386b5ba360ac2236bca",
    "incidence-billion-01/pins.json": "0adc33d67cc4dd6a7e860e064513cf41a2a92078f41349557b0245bb23ddb2f5",
    "incidence-billion-01/expected/storage.csv": "341c5a4b332a6f7959a3bd624ad0d9de8213133300d8380bd00b2eb1bdb19983",
    "incidence-six-01/data/streams.csv": "4e644ce2cf4f34ba87ed9e923ae0c52d714b48d4f56c88068463b061d46068dd",
}
MEMBERS = [
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "src",
    "crates",
    "vendor",
    "bench/vldb/wdbench/Cargo.toml",
    "bench/vldb/wdbench/Cargo.lock",
    "bench/vldb/wdbench/src",
    *("bench/results/" + name for name in PUBLIC),
]


def require(ok, why):
    if not ok:
        raise ValueError(why)


def small(path):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size < 65536,
        path.name,
    )
    return path.read_bytes()


def pinned(path, expected):
    data = small(path)
    require(sha256(data).hexdigest() == expected, f"changed {path.name}")
    return data


def inventory():
    data = pinned(HERE / "historical.sha256", INVENTORY)
    return {
        name: code
        for code, name in (row.split("  ") for row in data.decode("ascii").splitlines())
    }


def restore(target):
    """Add the historical final LF to Python templates before execution."""
    target.mkdir(mode=0o700)
    for name, code in inventory().items():
        if name == "README.md" or name.startswith("tiny/"):
            continue
        path = HERE / "source" / name
        data = (
            small(path.with_suffix(".py.in")) + b"\n"
            if name.endswith(".py")
            else small(path)
        )
        require(sha256(data).hexdigest() == code, f"bad historical source {name}")
        (target / name).write_bytes(data)


def check_whole(receipts, whole):
    ref = json.loads(receipts["incidence-billion-01/feed/graph.json"])
    seg = json.loads(receipts["incidence-billion-01/pins.json"])["whole"]
    orders = list(
        csv.DictReader(
            receipts["incidence-six-01/data/streams.csv"].decode().splitlines()
        )
    )
    require(
        ref["name"] == "derived-55-v1"
        and whole["rows"] == ref["triples"] == seg["rows"] == 1_253_567_798,
        "graph anchor",
    )
    require(
        ref["files"] == whole["files"]
        and whole["source"]
        == {
            "dictionary.unified": ref["files"]["dictionary.unified"],
            "graph.seg": {"size": seg["bytes"], "sha256": seg["image"]},
        },
        "physical input",
    )
    require(
        len(orders) == 6
        and whole["raw"] == {r["order"].lower(): r["sha256"] for r in orders},
        "full streams",
    )
    for r in orders:
        require(
            int(r["rows"]) == whole["rows"]
            and int(r["checked_bytes"]) == 24 * whole["rows"],
            "stream length",
        )


def synthetic(results, target):
    """Regenerate only synthetic source bytes using the public fixture model."""
    docs = {name: pinned(results / name, h) for name, h in PUBLIC.items()}
    pins = inventory()
    anchors = json.loads(pinned(target / "anchors.json", pins["anchors.json"]))
    check_whole(docs, anchors["whole"])
    # Only run the two published, hash-checked Python programs above.
    fixture = runpy.run_path(str(results / "incidence-semantics-01/fixture.py"))
    wire = runpy.run_path(str(results / "incidence-semantics-01/wire.py"))
    source = fixture["graph"]()
    graph = sorted(set(source))
    raw = "".join(" ".join(row) + " .\n" for row in source).encode("utf-8")
    require((len(source), len(graph)) == (222, 218), "fixture shape")
    data = wire["expected"](graph)
    directory = target / "tiny"
    (directory / "seg").mkdir(parents=True)
    (directory / "input.nt").write_bytes(raw)
    (directory / "seg" / "graph.seg").write_bytes(data["graph.seg"])
    for name in ("tiny/input.nt", "tiny/seg/graph.seg"):
        pinned(target / name, pins[name])
    tags = {"<": 1, "_": 2, '"': 3}
    ids = {
        term: i | (tags[term[0]] << 60)
        for i, term in enumerate(sorted({t for row in graph for t in row}))
    }
    require(len(ids) == 210, "term count")
    tiny = anchors["tiny"]
    require(tiny["rows"] == len(graph), "fixture count")
    for key, code in tiny["raw"].items():
        slots = ["spo".index(v) for v in key]
        rows = sorted(tuple(ids[row[j]] for j in slots) for row in graph)
        stream = b"".join(struct.pack("<3Q", *row) for row in rows)
        require(sha256(stream).hexdigest() == code, f"{key} fixture rows")
        if key in ("pso", "pos"):
            require(stream == data[key.upper()], "wire oracle")
    streams = json.loads(docs["incidence-semantics-01/streams.json"])
    require(
        streams["build"]["sha256"] == pins["tiny/seg/graph.seg"], "original fixture SEG"
    )


def complete(target):
    """After the native fixture build, check every regenerated source and file."""
    pins = inventory()
    names = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
    require(names == set(pins) - {"README.md"}, "unexpected restored fixture inventory")
    for name in names:
        pinned(target / name, pins[name])
    for script, expected, args in [
        ("register.py", "anchors.json", [target.parent / "engine"]),
        ("test.py", "test.json", []),
    ]:
        actual = subprocess.check_output(
            [sys.executable, "-IBS", "-Werror", target / script, *args]
        )
        require(actual == small(target / expected), f"{script} drift")
    print(
        "Verified generated native fixture, historical registration and negative controls."
    )


def stage(repository, work):
    repository = repository.resolve(strict=True)
    work = work.resolve()
    cmd = ["git", "--no-replace-objects", "-C", str(repository)]
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    top = subprocess.check_output(cmd + ["rev-parse", "--show-toplevel"], env=env)
    require(
        Path(os.fsdecode(top.rstrip(b"\n"))).resolve() == repository,
        "repository root required",
    )
    require(
        not work.is_relative_to(repository) and not work.is_relative_to(HERE),
        "choose a fresh external work directory",
    )
    actual = subprocess.check_output(
        cmd + ["rev-parse", "--verify", COMMIT + "^{tree}"], env=env
    )
    require(actual == (TREE + "\n").encode("ascii"), "missing frozen public revision")
    work.mkdir(mode=0o700)
    engine = work / "engine"
    engine.mkdir()
    with subprocess.Popen(
        cmd + ["archive", "--format=tar", COMMIT, "--", *MEMBERS],
        env=env,
        stdout=subprocess.PIPE,
    ) as proc:
        with proc.stdout as stream, tarfile.open(mode="r|", fileobj=stream) as archive:
            for item in archive:
                require(
                    item.isdir() or item.isfile(), "unexpected link or special file"
                )
                archive.extract(item, engine, filter="data")
            while stream.read(65536):
                pass
        require(proc.wait() == 0, "git archive failed")
    target = work / "acquisition"
    restore(target)
    synthetic(engine / "bench/results", target)
    subprocess.run(
        [
            sys.executable,
            "-IBS",
            "-Werror",
            target / "stage.py",
            engine,
            work / "build",
        ],
        check=True,
    )
    pinned(work / "build/examples/six969.rs", inventory()["six969.rs"])
    (work / "revision.txt").write_text(COMMIT + "\n" + TREE + "\n", encoding="ascii")


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="command", required=True)
    actions.add_parser("check").add_argument("--history", type=Path)
    actions.add_parser("restore").add_argument("destination", type=Path)
    st = actions.add_parser("stage")
    st.add_argument("repository", type=Path)
    st.add_argument("work", type=Path)
    actions.add_parser("complete").add_argument("work", type=Path)
    args = p.parse_args()
    if args.command == "restore":
        restore(args.destination)
    elif args.command == "stage":
        stage(args.repository, args.work)
    elif args.command == "complete":
        complete(args.work.resolve(strict=True) / "acquisition")
    else:
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "acquisition"
            restore(target)
            control = runpy.run_path(str(target / "control.py"))
            require(
                control["PLANS"]["all"] == ("pso", "sop", "ops", "pos", "spo", "osp"),
                "full order schedule",
            )
            require(control["PLANS"]["tiny"] == control["NAMES"], "tiny order schedule")
            for profile, rows in (("tiny", 218), ("all", 1_253_567_798)):
                registry = control["image"](profile)
                require(
                    registry["rows"] == rows
                    and set(registry["raw"]) == set(control["NAMES"]),
                    "registered shape",
                )
            print("Verified historical acquisition sources and schedules.")
            if args.history is not None:
                synthetic(args.history.resolve(strict=True), target)
                print(
                    "Reproduced synthetic SEG and six streams. Verified full-graph input commitments."
                )


if __name__ == "__main__":
    main()
