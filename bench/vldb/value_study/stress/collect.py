#!/usr/bin/env python3
"""Optional manual, untimed collection with a caller-supplied local TripleLight CLI."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess

from fixture import PIN, check_inputs, digest, registered, require


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def collect(root, name, binary, revision, layout):
    reg, texts, _ = registered()
    check_inputs(root, texts)
    require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", name) and name != "jena", "invalid collection label")
    fingerprint = sha(binary)
    if name in reg["engines"]:
        known = reg["engines"][name]
        require(revision is None and layout is None and fingerprint == known["binary_sha256"],
                "historical label requires its original binary")
        revision = known["revision"]
        layout = "source" if known["TL_VALUE_IDS"] == "source" else "legacy"
    require(revision and re.fullmatch("[0-9a-f]{40}", revision) and layout in ("legacy", "source"),
            "supply the full revision and layout for a new binary")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "RAYON_"))}
    env.update(TL_ADAPTIVE="stratified" if layout == "source" else "",
               TL_VALUE_IDS="source" if layout == "source" else "0", RAYON_NUM_THREADS="2")
    folder = root / name
    folder.mkdir(mode=0o700)
    image = folder / "image"
    common = reg["common"]
    opts = dict(env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    states = dict.fromkeys(texts, "blocked")
    wires = {}
    stage = "ready"
    for command in (["build-disk", root / "source.nt", image, *common["builder_flags"]], ["verify", image]):
        if subprocess.run([binary, *command], stdout=subprocess.DEVNULL, **opts).returncode:
            stage = command[0] + "_failed"
            break
    if stage == "ready":
        for key, raw in texts.items():
            dest = folder / (key + ".json")
            with dest.open("xb") as out:
                try:
                    run = subprocess.run([binary, "query", image, raw.decode(), *common["query_flags"]],
                                         stdout=out, timeout=common["deadline_s"], **opts)
                    states[key] = "error" if run.returncode else "ok"
                except subprocess.TimeoutExpired:
                    states[key] = "timeout"
            wires[key] = digest(dest.read_bytes())
    check_inputs(root, texts)
    require(sha(binary) == fingerprint, "changed executable")
    receipt = dict(registration=PIN, binary_sha256=fingerprint, revision=revision, layout=layout,
                   states=states, wires=wires, stage=stage)
    with (folder / "collection.receipt").open("x") as out:
        json.dump(receipt, out, sort_keys=True, indent=2)
        out.write("\n")
    return int(any(status != "ok" for status in states.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("name")
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--revision")
    parser.add_argument("--layout", choices=("legacy", "source"))
    args = parser.parse_args()
    os.umask(0o077)
    raise SystemExit(collect(args.root, args.name, args.binary.resolve(strict=True), args.revision, args.layout))
