"""Validate the frozen GCP projection matrix without running a timed worker."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from check_trials import inspect
from project_calls import MATCH_FIELDS, check_answers
from frame_metrics import LOGICAL
from project_cases import LAYOUTS, SPLITS, check_schedule, fixtures, jobs, name, resolve
from replay_campaign import check_logs
from trials import checksum, require
import layout_trials as layout

RECEIPT = "5b2f12471f7a24f87d91e9558c21f139e918ab9f3794395dd5a46acaa124d01c"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def paths(root):
    return sorted(p for p in root.rglob("*") if p.is_file())


def members(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in paths(root)}


def transfer(files):
    """Every execution-site file must still be present and byte identical."""
    recorded = files["CHECKSUMS"].decode().splitlines()
    actual = [f"{digest(files[k])}  ./{k}" for k in sorted(files) if k != "CHECKSUMS"]
    require(actual == recorded, "execution-site checksum mismatch")
    require(files["status"] == b"complete\n", "incomplete matrix")
    supplied = files["archives.sha256"].decode().splitlines()
    require(
        len(supplied) == 3
        and all(re.fullmatch("[0-9a-f]{64}", entry.split("  ", 1)[0]) for entry in supplied)
        and [entry.split("  ", 1)[1] for entry in supplied]
        == ["projectref1.tar.gz", "crjproj1.tar.gz", "confirm-project-driver.tar.gz"],
        "wrong build archives",
    )


def archive(root, output):
    files = members(root)
    transfer(files)
    raw = json.dumps(
        {k: v.decode() for k, v in files.items()}, sort_keys=True, separators=(",", ":")
    ).encode()
    with output.open("xb") as stream:
        stream.write(gzip.compress(raw, mtime=0))
    print(digest(output.read_bytes()))


def restore(source, output):
    raw = source.read_bytes()
    require(digest(raw) == RECEIPT, "different campaign receipt")
    files = {k: v.encode() for k, v in json.loads(gzip.decompress(raw)).items()}
    transfer(files)
    for member, contents in files.items():
        require(
            re.fullmatch(r"[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)?", member)
            and all(v not in (".", "..") for v in member.split("/")),
            "unsafe archive member",
        )
        path = output / member
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as stream:
            stream.write(contents)


def builds(root, inputs):
    results = {}
    for split in (*SPLITS, "frames"):
        ledger = {}
        n = inputs[split][0]["triples"]
        for variant in ("main", *(LAYOUTS if split == "frames" else ("control",))):
            record = read(root / f"build-{split}-{variant}.json")
            files = record["files"]
            require(
                set(files) == set(layout.FILES) and record["formats"] == layout.formats(variant),
                "different storage format",
            )
            layout.parity(ledger, variant, files)
            size = sum(f["bytes"] for f in files.values())
            require(
                size == record["store_bytes"]
                and size / n == record["bytes_per_triple"]
                and record["wall_s"] > 0
                and math.isclose(n / record["wall_s"], record["triples_per_s"])
                and record["peak_temporary_bytes"] <= record["peak_allocated_bytes"]
                and record["sample_period_ms"] == 5
                and record["samples"] > 0,
                "incorrect build metrics",
            )
            results[split, variant] = record
    return results


def compare(job, run, campaign, build):
    split, _, mode, phase, cap, _ = job
    diagnostics = phase == "diagnostic"
    runs = 1 if phase != "timed" else 2 if split == "held" else 3
    require(
        run["kernel"] == campaign["kernel"]
        and run["boot_sha256"] == campaign["boot_sha256"]
        and run["threads"] == 1
        and run["stats"] is False,
        "uncontrolled environment",
    )
    require(
        run["binaries"] == {k: v[mode] for k, v in campaign["binaries"].items()}
        and run["mode"] == mode
        and run["store"] == build["files"]["MANIFEST"]["sha256"],
        "wrong execution binary or store",
    )
    require(
        (run["memory_mib"], run["cache_mib"], run["timeout_s"], run["grace_s"]) == (cap, 128, 30, 2)
        and run["max_rows"] == 100000
        and run["max_bytes"] == 32 << 20,
        "changed trial limits",
    )
    require(
        run["diagnostics"] == diagnostics
        and run["warmups"] == int(not diagnostics)
        and run["runs"] == runs
        and run["schedule"][-1][0] == int(not diagnostics)
        and ("cache_pair" in run) == (phase == "cache"),
        "incorrect repetition protocol",
    )


def check_agreement(rows, split, layout, cap, physical, decisions):
    for arm, samples in rows.items():
        for row in samples:
            key = split, cap, arm, row["id"]
            raw = [{k: v for k, v in d.items() if not k.endswith("_ns")} for d in row["batches"]]
            measured = row["status"], row.get("typed"), raw
            require(
                physical.setdefault((key, layout), measured) == measured, "interface work disagreement"
            )
            if row["status"] == "ok":
                for d in raw:
                    if d["eligible"] and not d["fallback"]:
                        fields = (*LOGICAL, *MATCH_FIELDS, "demand_sha256")
                        verdict = tuple(d.get(k) for k in fields)
                        require(decisions.setdefault(key, verdict) == verdict, "layout changed decisions")


def audit(root, work):
    campaign = read(root / "campaign.json")
    complete = read(root / "complete.json")
    check_schedule(campaign)
    require(
        complete["campaign"] == checksum(root / "campaign.json")
        and set(complete["panels"]) == {name(j) for j in jobs()},
        "missing job receipt",
    )
    inputs = fixtures(work)
    images = builds(root, inputs)
    table, counters = {}, Counter()
    physical, decisions = {}, {}
    for job in jobs():
        split, variant, mode, phase, cap, arms = job
        path = root / name(job)
        image = images[split if split in SPLITS else "frames", variant]
        run, rows = inspect(path, resolve=resolve)
        compare(job, run, campaign, image)
        require(tuple(rows) == arms, "trial policies changed")
        counts = check_answers(split, variant, run, rows, inputs[split])
        if phase == "diagnostic":
            check_logs(path, rows)
            check_agreement(rows, split, variant, cap, physical, decisions)
        receipt = complete["panels"][name(job)]
        require(
            receipt["counts"] == counts and receipt["receipt"] == checksum(path / "complete.json"),
            "wrong job result",
        )
        table[split, variant, mode, phase, cap] = rows
        counters.update(counts)
    return dict(outcomes=dict(counters), campaign=campaign), images, table


def replay(path):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        restore(path, root)
        return audit(root, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--pack", type=Path)
    args = parser.parse_args()
    if args.pack:
        archive(args.pack, args.archive)
    else:
        print(json.dumps(replay(args.archive)[0]["outcomes"], sort_keys=True))
