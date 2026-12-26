"""One local CLI invocation per probe. Save every stdout before classifying it."""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import subprocess

from seed_probes import graph

LAYOUTS = {"legacy": dict(TL_ADAPTIVE="", TL_VALUE_IDS="0"),
           "source": dict(TL_ADAPTIVE="stratified", TL_VALUE_IDS="source")}
BUILD = ["--build-external", "--orders=4", "--parallel-load=1"]
QUERY = ["--disk"]
DEADLINE = 8


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def pin(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def validate(label, revision):
    require(re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,47}", label)
            and re.fullmatch("[0-9a-f]{40}", revision), "invalid label or revision")


def manifest(cases):
    here = Path(__file__).resolve().parent
    return dict(schema="fold-seeds-v1", graph=digest(graph()), layouts=LAYOUTS, threads=1,
                build=BUILD, query=QUERY, deadline_s=DEADLINE,
                code={k: pin(here / k) for k in ["seed_probes.py", "seed_capture.py", "seed_check.py"]},
                probes={k: dict(query=digest(p.query), kind=p.kind, columns=p.columns,
                                expected=digest(encode(p.rows))) for k, p in cases.items()})


def inputs(root, cases, create=False):
    expected = {"source.nt": graph(), "inputs.json": encode(manifest(cases))}
    expected.update({k + ".rq": p.query for k, p in cases.items()})
    folder = root / "inputs"
    if create:
        folder.mkdir()
        for key, data in expected.items():
            (folder / key).write_bytes(data)
    require({p.name: p.read_bytes() for p in folder.iterdir()} == expected, "input drift")
    return digest(expected["inputs.json"])


def image_pins(image, layout):
    indexes = {"spo", "pos", "pso", "osp"}
    members = indexes | {"MANIFEST", "dictionary.unified"}
    if layout == "source":
        members.add("values")
    require({p.name for p in image.iterdir()} == members, "unexpected image files")
    magic = b"RDFIDX07" if layout == "source" else b"RDFIDX05"
    for name in indexes:
        with (image / name).open("rb") as stream:
            require(stream.read(8) == magic, "unexpected index format")
    return {name: pin(image / name) for name in members}


def collect(root, folder, binary, layout, cases):
    folder.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "RAYON_"))}
    env.update(LAYOUTS[layout], RAYON_NUM_THREADS="1")
    image = folder / "image"
    for args in (["build-disk", root / "inputs/source.nt", image, *BUILD], ["verify", image]):
        subprocess.run([binary, *args], check=True, env=env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL)
    before = image_pins(image, layout)
    wires = {}
    for key, case in cases.items():
        cmd = [binary, "query", image, case.query.decode(), *QUERY]
        try:
            run = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                 timeout=DEADLINE)
            raw = run.stdout
            state = "ok" if run.returncode == 0 else "error"
        except subprocess.TimeoutExpired as exc:
            raw, state = exc.stdout or b"", "timeout"
        (folder / (key + ".json")).write_bytes(raw)
        wires[key] = [state, digest(raw)]
    require(before == image_pins(image, layout), "image changed during capture")
    return dict(image=before, wires=wires)


def inherit(root, prior, receipt, previous, report_sha):
    """Copy only the checked tiny files. Revalidate the copies during normal replay."""
    receipt.update(baseline=previous["baseline"], inherited_report=report_sha, arms=previous["arms"])
    for name, arm in previous["arms"].items():
        for layout, record in arm["layouts"].items():
            relative = Path("runs") / name / layout
            (root / relative / "image").mkdir(parents=True)
            for member in record["image"]:
                file = relative / "image" / member
                copyfile(prior / file, root / file)
            for key in record["wires"]:
                file = relative / (key + ".json")
                copyfile(prior / file, root / file)


def capture(root, arms, cases, prior=None):
    for label, binary, revision in arms:
        validate(label, revision)
        require(Path(binary).is_file(), "binary missing")
    require(arms and len({label.lower() for label, _, _ in arms}) == len(arms), "duplicate or missing arm")
    if prior:
        older = {name.lower() for name in prior[1]["arms"]}
        require(all(name.lower() not in older for name, _, _ in arms), "arm already exists")
    root.mkdir()
    receipt = dict(inputs=inputs(root, cases, True), baseline=arms[0][0], arms={})
    if prior:
        inherit(root, prior[0], receipt, prior[1], prior[2])
    for label, path, revision in arms:
        binary = Path(path).resolve(strict=True)
        before = pin(binary)
        layouts = {layout: collect(root, root / "runs" / label / layout, binary, layout, cases)
                   for layout in LAYOUTS}
        require(pin(binary) == before, "binary changed during capture")
        receipt["arms"][label] = dict(revision=revision, binary=before, layouts=layouts)
    (root / "receipt.json").write_bytes(encode(receipt))
