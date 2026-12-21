"""Run or verify the preregistered segmented frontier matrix."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .linear_inputs import ARTIFACTS, FIELDS, registration, write_fixtures
from .linear_model import ARMS, COLUMNS, DELIVERIES, GUARD, LEDGER, fixtures, prediction
from .validate import prove


def read_plan():
    plan = json.loads((ARTIFACTS / "linear-plan.json").read_bytes())
    prove(plan == registration(), "registration changed")
    return plan


def parse(raw):
    row = dict(zip(COLUMNS, raw.decode().rstrip("\n").split("\t"), strict=True))
    for k in ["ticket", *GUARD, *LEDGER]:
        n = int(row[k])
        prove(0 <= n < 1 << 64, "invalid unsigned counter")
        row[k] = n
    return row


def check(row, expected, quota, base):
    for k, v in expected.items():
        prove(row[k] == v, f"{k} expected {v}, saw {row[k]}")
    prove(row["status"] in {"ok", "memory"}, "answer mismatch or unexpected error")
    prove(row["peak"] <= quota, "exceeded quota")
    prove(not any(row[k] for k in ("reserved", "spill", "live", "cleanup")), "unreleased or spilled")
    prove(row["work"] == sum(row[k] for k in GUARD[5:12]), "work reconciliation")
    prove(row["migrations"] <= row["relinks"] <= row["probes"] - row["candidates"], "nested probes")
    if row["decision"] == "Empty":
        prove(row["status"] == "ok" and row["materialized"] == 0, "empty proof materialized")
        prove(row["peak"] == row["frontier"] + row["scratch"], "empty overlap")
    elif base is not None:
        prove(row["status"] == base["status"], "fallback changed the baseline result")
        prove(row["materialized"] == base["materialized"], "fallback changed materialization")
        prove(
            row["peak"] == max(base["peak"], row["frontier"] + row["scratch"]),
            "fallback overlapping grants",
        )


def compare(pair, left, right):
    for k in ("work", "peak"):
        sign = "less" if left[k] < right[k] else "same" if left[k] == right[k] else "more"
        pair[k + "_" + sign] += 1
    pair[left["status"] + "_vs_" + right["status"]] += 1
    pair[left["decision"] + "_vs_" + right["decision"]] += 1


def verify(stream):
    plan = read_plan()
    h = sha256()
    tickets = 0
    totals = {d: {arm: Counter() for arm in ARMS} for d in DELIVERIES}
    comparisons = {}
    regimes = {}
    for i, case in enumerate(fixtures()):
        for policy, quota, vertices, work in case.settings():
            expected = {arm: prediction(case, arm, quota, vertices, work) for arm in ARMS}
            for delivery in DELIVERIES:
                rows = {}
                for arm in ARMS:
                    raw = stream.readline()
                    h.update(raw)
                    row = parse(raw)
                    key = (i, policy, delivery, arm)
                    try:
                        prove(tuple(row[k] for k in COLUMNS[:4]) == key, "wrong row")
                        check(row, expected[arm], quota, rows.get("off"))
                    except ValueError as exc:
                        raise ValueError(f"failed at {key}") from exc
                    rows[arm] = row
                    total = totals[delivery][arm]
                    total.update({k: row[k] for k in FIELDS})
                    total[row["decision"]] += 1
                    total[row["status"]] += 1
                    if delivery == "ids":
                        group = regimes.setdefault(policy, {}).setdefault(arm, Counter())
                        group[row["decision"]] += 1
                        group[row["status"]] += 1
                    tickets += 1
                if delivery == "ids":
                    for arm in ("count", "align", "batch"):
                        pair = comparisons.setdefault(policy, {}).setdefault(arm, Counter())
                        compare(pair, rows["linear-" + arm], rows[arm])
    prove(tickets == plan["tickets"] and not stream.readline(), "ticket denominator")
    return dict(
        schema=1,
        tickets=tickets,
        uncompressed_sha256=h.hexdigest(),
        totals=totals,
        ids_regimes=regimes,
        ids_linear_vs_tiered=comparisons,
    )


def identity(directory, binary):
    prove(not subprocess.check_output(["git", "status", "--porcelain"]), "dirty worktree")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    worker = {"revision": revision, "sha256": sha256(binary.read_bytes()).hexdigest()}
    (directory / "worker.json").write_text(json.dumps(worker, sort_keys=True) + "\n")
    return worker


def run(binary, directory):
    plan = read_plan()
    prove(shutil.disk_usage(directory.parent).free >= (15 << 30) + (256 << 20), "disk guard")
    directory.mkdir(mode=0o700)
    worker = identity(directory, binary)
    write_fixtures(directory, plan)
    prove(shutil.disk_usage(directory).free >= (15 << 30) + (32 << 20), "disk guard")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "WDBENCH"))}
    env.update(WDBENCH_LINEAR_DIR=str(directory), RAYON_NUM_THREADS="1")
    with (directory / "worker.log").open("xb") as log:
        subprocess.run(
            [
                binary,
                "--ignored",
                "--exact",
                "--test-threads=1",
                "--nocapture",
                "component::linear::physical::registered",
            ],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    target = directory / "output.tsv"
    with target.open("rb") as f:
        result = verify(f)
    result["worker"] = worker
    with (directory / "linear.tsv.gz").open("xb") as f:
        f.write(gzip.compress(target.read_bytes(), mtime=0))
    with (directory / "linear-summary.json").open("x") as f:
        print(json.dumps(result, sort_keys=True, indent=2), file=f)
    print(result["tickets"], "tickets verified")


def replay():
    published = json.loads((ARTIFACTS / "linear-summary.json").read_bytes())
    worker = published.pop("worker")
    prove(
        len(bytes.fromhex(worker["revision"])) == 20 and len(bytes.fromhex(worker["sha256"])) == 32,
        "worker identity",
    )
    with gzip.open(ARTIFACTS / "linear.tsv.gz", "rb") as f:
        prove(verify(f) == published, "summary differs")
    print(published["tickets"], "tickets replayed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("plan")
    subs.add_parser("replay")
    launch = subs.add_parser("run")
    launch.add_argument("binary", type=Path)
    launch.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        print(json.dumps(registration(), sort_keys=True, indent=2))
    elif args.action == "run":
        run(args.binary.resolve(), args.directory.resolve())
    else:
        replay()


if __name__ == "__main__":
    main()
