#!/usr/bin/env python3
"""Verify the two GCP studies, all order reversals and observed cycle costs."""
import argparse
from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path
from uuid import UUID

import arm_order
import check_comparison
import check_progress
from check_comparison import require
from plan import LIMITS, PANELS


# The original unredacted setup digests remain in each capture seal.
# Only the boot token changes. Every observation retains its exact bytes.
SOURCES = {
    "main": "520cb5ef7187cb621f71f8efd825181b8f973f03",
    "integrated": "dad8f8e1d377169cbc193a1fb2bf33f8d47a625f",
    "progressive": "e7e42a6c542065b804a0f3ede5eb3a46feab10f7",
}
SEALS = {
    "integrated": {
        "setup.json": "97caa6a939f536cf86212d805ea6ae799be66cf3720cee631659db3e57c23ce9",
        "samples.jsonl": "1f13b26d4317f947e45c3c6eed2547ad9329011387ea6b1f1f89f53ebf1d0a8a",
        "frames.json": "07b199e89b0c6a1df91861cd97844527af868365da84abf522db5fb13917fbb4",
    },
    "progressive": {
        "setup.json": "44ba3de61e62f3348c9f6b6f2912b5ff3e841a5e968bf42e0ccb369c0d4f2c79",
        "samples.jsonl": "b45fbb805aaa74f2ba8e633148bbae52efc4e7329d726935775b3fd24432170d",
    },
}
PUBLIC = {
    "integrated": "80c01d381a174f638ea195c3e6dc5180d5f73ef922ca22000e0d12f2d023a68b",
    "progressive": "db0cc1ff8bee637617e9db0432ab582721f6b21682e0fb8f85eff727e8cd0c3c",
}


def common(name, setup):
    require(setup["commits"] == dict(main=SOURCES["main"], candidate=SOURCES[name]),
            "different measured sources")
    return [setup[k] for k in ("boot", "kernel", "host", "triples", "source_sha256",
                               "query_sha256", "limits", "rayon_threads", "stats")] + [
        setup["binaries"]["main"]]


def publish(source, root):
    """Validate the private input seals and boot equality before pseudonymizing."""
    studies = {}
    for name, seal in SEALS.items():
        directory = source / f"confirm-{name}-results"
        require((directory / "status").read_bytes() == b"complete\n" and
                json.loads((directory / "complete.json").read_bytes()) == seal, "wrong capture")
        studies[name] = check_comparison.artifacts(directory, seal)
    left, right = (common(k, json.loads(v["setup.json"])) for k, v in studies.items())
    require(left == right, "different environments")
    boot = left[0].encode()
    alias = str(UUID(bytes=sha256(boot).digest()[:16], version=4)).encode()
    root.mkdir()
    for name, records in studies.items():
        target = root / name
        target.mkdir()
        for filename, data in records.items():
            if filename == "setup.json":
                require(data.count(boot) == 1, "expected one boot token")
                data = data.replace(boot, alias)
                require(sha256(data).hexdigest() == PUBLIC[name], "wrong redacted metadata")
            if filename == "samples.jsonl":
                filename += ".gz"
                data = gzip.compress(data, mtime=0)
            (target / filename).write_bytes(data)
        write(target / "complete.json", {**SEALS[name], "setup.json": PUBLIC[name]})


def load(root, name):
    target = root / name
    files = {"complete.json", "setup.json", "samples.jsonl.gz"}
    if name == "integrated":
        files.add("frames.json")
    require({p.name for p in target.iterdir()} == files, "missing or shadowed artifact")
    seal = {**SEALS[name], "setup.json": PUBLIC[name]}
    require(json.loads((target / "complete.json").read_bytes()) == seal, "altered public seal")
    data = check_comparison.artifacts(target, seal)
    setup = json.loads(data["setup.json"])
    rows = list(map(json.loads, data["samples.jsonl"].splitlines()))
    if name == "integrated":
        checked = check_comparison.summarize(setup, json.loads(data["frames.json"]), rows)
    else:
        checked = check_progress.summarize(setup, rows)
    return common(name, setup), rows, checked


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")


def check(root, details=None):
    if details:
        details.mkdir()
    summary, shared = {}, []
    for name in SEALS:
        common_fields, rows, checked = load(root, name)
        # Require byte-identical independent V5 files across the two jobs.
        shared.append((common_fields, next(r["files"] for r in rows if r.get("arm") == "main")))
        workers = {r["ordinal"]: r["resident_bytes"] for r in rows if r["kind"] == "query"}
        require(not any(workers.values()), "residual cache pages changed comparison population")
        turns = arm_order.summarize(rows, checked)
        summary[name] = dict(records=Counter(r["kind"] for r in rows),
                             completed=Counter(r["mode"] for r in rows if r["kind"] == "query"),
                             zero_resident_workers=len(workers),
                             outcomes=sum((v["counts"] for v in turns.values()), Counter()),
                             alternative_reversals=sum(v["alternative_reversals"] for v in turns.values()))
        if name == "integrated":
            extra = {"joint": [(k+"-off", k+"-on") for k in ("adaptive", "combined", "shared")]}
            for group in ("posting", "seed", "seek"):
                arms = PANELS[group][1]
                extra[group] = list(zip(arms, arms[1:]))
            additional = arm_order.summarize(rows, {"paired_time_ratios": {}}, adjacent=extra)
        else:
            pairs = [(k, "progressive") for k in ("main", "posting", "adaptive", "feedback", "carry")]
            additional = arm_order.cumulative(rows, LIMITS["runs"]+1, pairs)
        if details:
            write(details / (name+".json"), checked)
            write(details / (name+"-orders.json"), turns)
            write(details / (name+"-profile.json"), arm_order.profile(rows))
            write(details / (name+"-supplement.json"), additional)
    require(shared[0] == shared[1], "boot, main binary, V5 files or common inputs disagree")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--package-from", type=Path, help="read the two original transfers")
    parser.add_argument("--details", type=Path, help="write every verification and paired comparison")
    args = parser.parse_args()
    if args.package_from:
        publish(args.package_from, args.archive)
    print(json.dumps(check(args.archive, args.details), indent=2, sort_keys=True))
