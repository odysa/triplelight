#!/usr/bin/env python3
"""Optional untimed paired rerun with a local CLI. The offline checker launches no process."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess

import wide_check as wc


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def query(command, env, deadline, arm):
    try:
        run = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=deadline)
    except subprocess.TimeoutExpired as exc:
        return "timeout", exc.stdout or b""
    if run.returncode:
        return "error", run.stdout
    labels = [line.split("=", 1)[1] for line in run.stderr.decode(errors="replace").splitlines()
              if line.startswith("wide-integer-aggregates=")]
    if arm == "default" and not labels:
        return "ok", run.stdout
    if arm == "diagnostic" and len(labels) == 1 and labels[0] in wc.DECISIONS:
        return labels[0], run.stdout
    return "invalid-decision", run.stdout


def collect(root, binary, revision):
    wc.require(re.fullmatch("[0-9a-f]{40}", revision), "full revision required")
    spec, texts, _, pairs = wc.frozen()
    engine = spec["engine"]
    fingerprint = sha(binary)
    wc.fixture.materialize(root, texts)
    image = root / "image"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "RAYON_"))}
    env.update(engine["environment"])
    common = wc.fixture.registered()[0]["common"]
    for command in (["build-disk", root / "source.nt", image, *common["builder_flags"]], ["verify", image]):
        subprocess.run([binary, *command], env=dict(env, RAYON_NUM_THREADS=common["RAYON_NUM_THREADS"]),
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True)
    before = wc.image_hashes(root, spec)
    wc.require(before == engine["image_sha256"], "rebuilt store differs from registered legacy image")
    for arm in wc.ARMS:
        (root / arm).mkdir()
    cases = {}
    for name in pairs:
        command = [binary, "query", image, texts[name].decode(), *engine["query_flags"]]
        cases[name] = {}
        for arm in wc.ARMS:
            args = command if arm == "default" else [*command, engine["diagnostic_flag"]]
            status, raw = query(args, env, engine["deadline_s"], arm)
            (root / arm / (name + ".json")).write_bytes(raw)
            cases[name][arm] = [status, wc.digest(raw)]
    wc.fixture.check_inputs(root, texts)
    wc.require(sha(binary) == fingerprint and wc.image_hashes(root, spec) == before, "binary or image changed")
    meta = dict(registration=wc.PIN, revision=revision, binary_sha256=fingerprint, image=before, cases=cases)
    with (root / "receipt.json").open("x") as stream:
        json.dump(meta, stream, indent=2, sort_keys=True)
        stream.write("\n")
    replay = wc.check_capture(root, spec, texts, pairs.keys())
    return int(replay != pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    options = parser.parse_args()
    os.umask(0o077)
    raise SystemExit(collect(options.root, options.binary.resolve(strict=True), options.revision))
