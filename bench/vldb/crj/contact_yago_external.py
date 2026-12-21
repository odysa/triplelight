"""Replay the two independent RDF engines on the extra conjunctive controls."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

from contact_demo import checksum, require
from contact_yago_cases import GRAPH, cases

DIGESTS = {
    "arq": "f948c8e0440bee21090d96777b5a15b0093867b9ef05f08299dc09a9f072ff11",
    "ox": "4564674c5a85d73e11f937c8f907e254ab5f36b29b2e881746269c16a0ae9808",
    "late": "3af426fe1c8d8134aaee2d3eafb3b206c22b9560a4826e17cf533d13a9aec214",
}


def verify(root, refs, *, published=True):
    references = [r for r in refs if r["group"] == "control"]
    counts = {}
    expired = []
    for name, sha in DIGESTS.items():
        data = (root / (name + ".jsonl")).read_bytes()
        if published:
            require(checksum(data) == sha, "different external journal")
        rows = list(map(json.loads, data.splitlines()))
        if name != "late":
            h = rows.pop(0)
            require(
                h["engine"] == name
                and h["nt"] == GRAPH
                and h["triples"] == 299694
                and h["metadata"]["timeout"] == 8
                and h["metadata"]["pyoxigraph"] == "0.5.13",
                "external metadata drift",
            )
        group = references if name != "late" else expired
        counts[name] = Counter()
        for entry, ref in zip(rows, group, strict=True):
            require(
                entry["label"] == ref["name"]
                and entry["sha256"] == ref["sha256"]
                and entry["ordered"] is False
                and 0 < entry["ref_ns"] <= entry["wall_ns"],
                "external probe identity",
            )
            if name == "late":
                require(entry["engine"] == "arq" and entry["timeout"] == 60, "retry clock changed")
            status = entry["status"]
            counts[name][status] += 1
            if status == "ok":
                require(entry["typed"] == ref["target"], "external mismatch")
            else:
                require(status == "timeout" and "typed" not in entry, "bad external result")
                if name == "arq":
                    expired.append(ref)
    return counts


def reproduce(inputs, panel, java, output, checkout):
    controls = [(n, q, m) for n, q, m in cases(inputs) if m["group"] == "control"]
    require(checksum((panel / "compact.nt").read_bytes()) == GRAPH, "different external base")
    worker = Path(__file__).with_name("contact_yago_reference.py")
    output.mkdir(mode=0o700)
    subprocess.run(
        [sys.executable, "-B", worker, panel, java, output, checkout],
        input=json.dumps(controls).encode(),
        check=True,
    )
    return verify(output, [dict(name=n, **m) for n, _, m in controls], published=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("inputs", "panel", "java", "output", "checkout"):
        parser.add_argument(key, type=Path)
    print(json.dumps(reproduce(**vars(parser.parse_args())), sort_keys=True))
