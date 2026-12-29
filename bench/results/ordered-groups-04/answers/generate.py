"""Rebuild one graph and its ordered SPARQL requests. Refuse changed inputs."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures
from fixtures import ROOT, need, sha
from grade import PINS


def payload(scale, lock=None):
    """Generate the data. Preserve the measured panel's byte-pinned answer and trace tables."""
    need(scale in PINS, "unknown scale")
    base = ROOT / scale
    manifest = (base / "manifest.json").read_bytes()
    need(sha(manifest) == PINS[scale], "manifest changed")
    contract = json.loads(manifest)
    jobs = list(fixtures.requests())
    roster = "".join(f"{job.name}\t{job.text}\n" for job in jobs).encode("ascii")
    need(roster == (ROOT / "requests.tsv").read_bytes(), "query generation changed")
    files = {
        "manifest.json": manifest,
        "graph.nt": fixtures.graph(scale, lock),
        "requests.tsv": roster,
        "expected.tsv": (base / "expected.tsv").read_bytes(),
        "diagnostics.tsv": (base / "diagnostics.tsv").read_bytes(),
    }
    for name in ("graph.nt", "requests.tsv", "expected.tsv", "diagnostics.tsv"):
        need(sha(files[name]) == contract[Path(name).stem + "_sha256"], f"modified {name}")
    for job in jobs:
        files[f"queries/{job.name}.rq"] = (job.text + "\n").encode("ascii")
    need(len(files) == 5 + contract["cases"] == 5 + len(jobs), "nonunique query name")
    return files


def write(files, out):
    out.mkdir()
    (out / "queries").mkdir()
    for name, data in files.items():
        with (out / name).open("xb") as stream:
            stream.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale", choices=PINS, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new directory")
    parser.add_argument(
        "--lock", type=Path, help="independently derive cargo.tsv from the original Cargo.lock"
    )
    args = parser.parse_args()
    generated = payload(args.scale, args.lock)
    write(generated, args.out)
    print(generated["manifest.json"].decode("ascii"), end="")
