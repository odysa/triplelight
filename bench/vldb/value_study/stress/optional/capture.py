#!/usr/bin/env python3
"""Optional manual collection from one local TripleLight CLI, with no performance comparisons."""

import argparse
import os
from pathlib import Path
import re
import subprocess

from optional_check import cases, check_inputs, encode, fixture, require
from collect import sha


def collect(root, name, binary, revision, layout):
    require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", name)
            and re.fullmatch("[0-9a-f]{40}", revision)
            and layout in {"legacy", "source"}, "invalid arm, revision or layout")
    probes = cases()
    check_inputs(root, probes)
    fingerprint = sha(binary)
    folder = root / name
    folder.mkdir(mode=0o700)
    image = folder / "image"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "RAYON_"))}
    common = fixture.registered()[0]["common"]
    env.update(TL_ADAPTIVE="stratified" if layout == "source" else "",
               TL_VALUE_IDS="source" if layout == "source" else "0", RAYON_NUM_THREADS=common["RAYON_NUM_THREADS"])
    opts = dict(env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for command in (["build-disk", root / "source.nt", image, *common["builder_flags"]], ["verify", image]):
        subprocess.run([binary, *command], stdout=subprocess.DEVNULL, check=True, **opts)
    states, wires = {}, {}
    for key, case in probes.items():
        path = folder / (key + ".json")
        with path.open("xb") as stream:
            try:
                run = subprocess.run([binary, "query", image, case.query.decode(), *common["query_flags"]],
                                     stdout=stream, timeout=common["deadline_s"], **opts)
                states[key] = "ok" if run.returncode == 0 else "error"
            except subprocess.TimeoutExpired:
                states[key] = "timeout"
        wires[key] = sha(path)
    check_inputs(root, probes)
    require(sha(binary) == fingerprint, "binary changed during capture")
    record = dict(inputs_sha256=sha(root / "inputs.json"), binary_sha256=fingerprint,
                  revision=revision, layout=layout, states=states, wires=wires)
    (folder / "collection.receipt").write_bytes(encode(record))
    return int(set(states.values()) != {"ok"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("name")
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--layout", choices=("legacy", "source"), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    raise SystemExit(collect(args.root, args.name, args.binary.resolve(strict=True), args.revision, args.layout))
