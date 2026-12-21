#!/usr/bin/env python3
"""Reconcile POS artifacts, physical cost bounds and the cap counterexample."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

from check_comparison import require
import check_pos
from pos_oracle import Frame, certificate, charge
import pos_plan as plan
import pos_tie

# Digests cover the exact decompressed bytes in the measured order.
SEALS = {
    "citations-v6": "785553b25899bd97a656036e29ec5d98bf58fc01b92ec5b854873195482840cc",
    "compact-v6": "1a717cc88b2cc17c030c7382a45daf72cf66b575388a01c28a5f2ccab5c09167",
    "ontology-v6": "be983b868e7b2b720399ab2706637c54859c9ca6d1571a80a65d48266ddc6bdb",
    "sp2-v6": "452163be196c02f591b089ed227a2e22901000fd0971e89030badc279da56897",
    "synthetic-v5": "293b24cba42d903f29672896c52f1b2e989e68e822e83bfb8d22f7d82c1e268b",
    "synthetic-v6": "7b14c5be752062d809e0996a1e592625ee3df9315118a290df36f1113a0a748b",
}
WITNESS = "bf615a0d39ee39f512caa6b8ab9a8863365cf373abd17ffc58e47ef405ec5bcb"
FAILURE = "2d368db35a61c7d8d69036b7d6057c9d0f79e79d49c1478a69594dc1616e3aeb"
PRIOR_STORES = "cf031b941c74673debda2e5dd8485d94c62f87a14de706620625937c38a41b5e"


def witness(directory, binary):
    failure = (directory / "tie-first.txt").read_bytes()
    raw = (directory / "tie.json").read_bytes()
    require(sha256(raw).hexdigest() == WITNESS and sha256(failure).hexdigest() == FAILURE,
            "missing failure or changed counterexample")
    example = json.loads(raw)
    files = example["files"]
    require(example["binary"] == binary and example["revision"] == plan.REVISION and
            example["verified"] == ["independent", "shared", "priced", "witness"] and
            files["independent"] == files["priced"], "wrong witness control")
    for name in ("shared", "witness"):
        for key in ("dictionary.unified", "spo", "osp", "pso"):
            require(files[name][key] == files["independent"][key], "witness unrelated change")
    saved = files["independent"]["pos"]["bytes"] - files["witness"]["pos"]["bytes"]
    frames = [Frame(1, i > 0, 283, 283, i) for i in range(pos_tie.BLOCKS)]
    proof = certificate(frames, True, pos_tie.WEIGHT, pos_tie.CALL)
    optimum = charge(frames, {len(frames) - 1}, True, pos_tie.WEIGHT, pos_tie.CALL)
    require(saved == 261 and proof == example["certificate"] and optimum == example["witness"]
            and proof["lower"] == optimum["score"] < proof["upper"], "uncertified witness")
    return dict(proof=proof, exact=optimum, ratio=proof["upper"] / proof["lower"])


def verify(directory, details=None):
    if details:
        details.mkdir()
    cohort, counts, optima, decisions = None, Counter(), Counter(), Counter()
    synthetic = {}
    _, answers = plan.queries()
    for graph, codec in plan.PANELS:
        name = f"{graph}-{codec}"
        raw = gzip.decompress((directory / (name + ".jsonl.gz")).read_bytes())
        require(sha256(raw).hexdigest() == SEALS[name], "altered trial")
        checked = check_pos.verify(raw, graph, codec, answers)
        s = checked["setup"]
        match = [s[k] for k in ("boot_sha256", "binaries", "system", "machine", "kernel")]
        if not cohort:
            cohort = match
        require(match == cohort and s["system"] == "Darwin", "different boots or binaries")
        if graph == "synthetic":
            first = list(map(json.loads, raw.splitlines()[1:3]))
            labels = ("control", "shared") if codec == "v5" else ("adaptive", "combined")
            synthetic.update({k: r["files"] for k, r in zip(labels, first, strict=True)})
        for key, data in checked["oracle"].items():
            optima["matched" if not data["gap"] else "suboptimal"] += 1
            optima["closed_bound"] += int(data["proof"]["fallback_lower"] ==
                                           data["proof"]["fallback_upper"])
            decisions[checked["arms"][key]["decision"]] += 1
        counts.update(checked["completed"])
        counts["builds"] += len(checked["arms"])
        if details:
            (details / (name + ".json")).write_text(json.dumps(checked, indent=2, sort_keys=True) + "\n")
    require(sha256(json.dumps(synthetic, sort_keys=True).encode()).hexdigest() == PRIOR_STORES,
            "synthetic controls differ from frozen prior files")
    tie = witness(directory, cohort[1]["triplelight"])
    return dict(completed=counts, priced=decisions, optima=optima, counterexample=tie)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.details), indent=2, sort_keys=True))
