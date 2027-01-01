"""Build and reopen one scale with the trial CLI. Run in a fresh output folder."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from check import ROOT, require


def pins(name):
    return {path: digest for digest, path in
            (line.split() for line in (ROOT / name).read_text().splitlines())}


def validate(path, digest):
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == digest, path)


def execute(prefix, *args):
    out = Path(prefix + ".jsonl")
    with out.open("xb") as log, Path(prefix + ".err").open("xb") as err:
        subprocess.run(args, check=True, stdout=log, stderr=err, env=dict(os.environ, RAYON_NUM_THREADS="1"))
    return [json.loads(row) for row in out.read_text().splitlines()]


def replay(binary, source):
    scale = source.stem
    validate(source, pins("data.sha256")[source.name])
    panels = json.loads(gzip.decompress((ROOT / "runs.json.gz").read_bytes()))
    for suffix, arms in [("", ["single", "lists", "early"]), ("-more", ["tier", "cap", "lists"])]:
        panel = panels[scale + suffix]
        queries = Path(scale + suffix + ".json")
        with queries.open("x") as f:
            json.dump(panel["queries"], f)
        for arm in arms:
            ref = panel["runs"][arm]
            engine = "D-" + arm if arm in ("single", "tier") else "D-lists"
            stem = scale + "-" + ("more" if arm == "cap" else arm)
            image = Path(stem + ".img")
            label = scale + suffix + "." + arm
            if not (suffix and arm == "lists"):
                action = ["build", source, image]
                if "certificate" in ref:
                    cert = ref["certificate"]
                    action = ["certify", source, image, str(cert["stride"]), str(cert["budget"])]
                build, = execute(label + ".build", binary, engine, *action)
                require(build["size"] == ref["build"]["size"], label)
            validate(image, pins("images.sha256")[image.name])
            for phase in ("proof", "time"):
                header, *events = execute(label + "." + phase, binary, engine, phase, image, queries)
                require(header["size"] == ref["build"]["size"], label)
                for r, gold in zip(events, ref[phase][1:], strict=True):
                    require(all(r[k] == gold[k] for k in
                                ("slot", "rows", "sha256", "fold", "read_bytes", "scalar")), label)
                print(label, phase, len(events), sum(r["ns"] for r in events)/1e6)


if __name__ == "__main__":
    replay(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
