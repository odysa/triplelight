"""macOS replay against both pinned SPO projections in a fresh directory."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

base = Path(sys.argv[1])
binary = Path(sys.argv[2]).resolve()
panels = json.loads(gzip.decompress((base / "runs.json.gz").read_bytes()))


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(name, *args, refuse=False):
    with open(name + ".jsonl", "xb") as out, open(name + ".err", "xb") as err:
        status = subprocess.run(
            ["/usr/bin/time", "-l", binary, *map(str, args)],
            stdout=out,
            stderr=err,
            env=dict(os.environ, RAYON_NUM_THREADS="1"),
        )
    if (status.returncode == 0) == refuse:
        raise RuntimeError(name)


arms = ["D-lists", "D-nibble"]
for i, line in enumerate((base / "data.sha256").read_text().splitlines()):
    digest, name = line.split()
    source = Path(name)
    assert sha(source) == digest
    scale = source.stem
    old = panels[scale + "-more"]
    cert = old["runs"]["cap"]["certificate"]
    query = Path(scale + ".json")
    query.write_text(json.dumps(old["queries"]))
    for arm in arms[:: 1 - 2 * i]:
        stem = scale + "-" + arm
        image = Path(stem + ".img")
        print("build", stem, flush=True)
        run(
            stem + "-build",
            arm,
            "certify",
            source,
            image,
            cert["stride"],
            cert["budget"],
        )
        Path(stem + ".sha256").write_text(sha(image) + "\n")
        run(stem + "-proof", arm, "proof", image, query)
    for t, step in enumerate([1, -1, -1, 1]):
        for arm in arms[::step]:
            stem = scale + "-" + arm
            run(stem + "-time" + str(t), arm, "time", stem + ".img", query)
    if scale == "1m":
        row = json.loads(Path("1m-D-nibble-build.err").read_text().splitlines()[0])
        denied = Path("denied.img")
        assert not denied.exists()
        run(
            "denied",
            "D-nibble",
            "certify",
            source,
            denied,
            cert["stride"],
            row["bytes"] - 1,
            refuse=True,
        )
        assert not denied.exists()
