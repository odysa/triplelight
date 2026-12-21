"""Registered synthetic Rust execution against the analytical cursor model."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from . import cases, minimax
from .physical_cost import ARMS, COLUMNS, GUARD, LEDGER, predict
from .validate import prove

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
ARTIFACTS = ROOT / "bench/results/runtime-accounting/flow"
SOURCES = ("cases.py", "model.py", "minimax.py", "physical_cost.py", "physical.py")
MODES = ("ids", "owned")
FIELDS = ("leading", "counts", "spoke", "closure", "work", "omissions", "peak", "admitted", "materialized")
PAIRS = (
    ("seek-1", "count-1"),
    ("seek-2", "count-2"),
    ("seek-all", "count-all"),
    ("seek-1", "reset-align"),
    ("seek-2", "reset-align"),
    ("seek-all", "reset-align"),
    ("omit", "seek-all"),
    ("coin-0", "seek-all"),
    ("coin-1", "seek-all"),
    ("coin-max", "seek-all"),
    ("coin-0", "reset-align"),
)


def corpus():
    for name, length, case in minimax.examples():
        if length in (2, 16, 64):
            yield name, case
    for name, case, _ in cases.sampled():
        yield name, case


def line(case):
    def family(rows):
        return "|".join(",".join(map(str, row)) or "-" for row in rows)

    return (family(case.primary) + "\t" + family(case.fixed) + "\n").encode()


def registration():
    h = sha256()
    families = Counter()
    for name, case in corpus():
        h.update(line(case))
        families[name] += 1
    return {
        "schema": 1,
        "fixtures": families,
        "input_sha256": h.hexdigest(),
        "tickets": sum(families.values()) * len(MODES) * len(ARMS),
        "sources": {name: sha256((HERE / name).read_bytes()).hexdigest() for name in SOURCES},
        "arms": list(ARMS),
        "modes": list(MODES),
        "columns": COLUMNS,
        "pairs": list(map(list, PAIRS)),
        "bytes": 32 << 20,
        "work": 1 << 22,
    }


def read_plan():
    plan = json.loads((ARTIFACTS / "physical-plan.json").read_bytes())
    prove(plan == registration(), "registration changed")
    return plan


def parse(raw):
    fields = raw.decode().rstrip("\n").split("\t")
    row = dict(zip(COLUMNS, fields, strict=True))
    for key in ["case", "rows"] + GUARD + LEDGER:
        value = int(row[key])
        prove(0 <= value < 1 << 64, "invalid unsigned observation")
        row[key] = value
    return row


def check(row, prediction):
    for key, value in prediction.items():
        prove(row[key] == value, f"{key} expected {value}, observed {row[key]}")
    prove(row["status"] == "ok", "answer disagreement or query failure")
    prove(row["peak"] <= 32 << 20, "reservation budget")
    prove(not any(row[k] for k in LEDGER[4:]), "unreleased, refused or spilled bytes")
    prove(row["work"] == sum(row[k] for k in GUARD[6:]), "work reconciliation")
    if row["decision"] == "Empty":
        prove(row["peak"] == row["frontier"] + row["scratch"], "empty reservation overlap")
        prove(row["materialized"] == 0, "materialized empty proof")


def add_pair(counters, row, base):
    for metric in ("work", "peak"):
        side = "less" if row[metric] < base[metric] else "equal" if row[metric] == base[metric] else "more"
        counters[metric][side] += 1


def verify(stream):
    plan = read_plan()
    h = sha256()
    totals = {arm: Counter() for arm in ARMS}
    paired = {left + "/" + right: {"work": Counter(), "peak": Counter()} for left, right in PAIRS}
    family_totals = {}
    tickets = 0
    statuses = Counter()
    for i, (name, case) in enumerate(corpus()):
        per_family = family_totals.setdefault(name, {arm: Counter() for arm in ARMS})
        expected = {arm: predict(case, arm) for arm in ARMS}
        guards = {}
        observed_probes = set()
        for mode in MODES:
            rows = {}
            for arm in ARMS:
                raw = stream.readline()
                h.update(raw)
                row = parse(raw)
                try:
                    prove((row["case"], row["mode"], row["arm"]) == (i, mode, arm), "ticket order")
                    check(row, expected[arm])
                    guard = tuple(row[k] for k in GUARD)
                    prove(guards.setdefault(arm, guard) == guard, "mode changed the speculative walk")
                except ValueError as exc:
                    raise ValueError(f"case {i} {name} {mode} {arm} failed") from exc
                if arm != "off":
                    observed_probes.add(row["probes"])
                tickets += 1
                statuses[row["status"]] += 1
                rows[arm] = row
                if mode == "ids":
                    totals[arm].update({k: row[k] for k in FIELDS})
                    totals[arm][row["decision"]] += 1
                    per_family[arm].update({k: row[k] for k in ("work", "leading", "omissions")})
            if mode == "ids":
                for left, right in PAIRS:
                    add_pair(paired[left + "/" + right], rows[left], rows[right])
        prove(len(observed_probes) == 1, "same discovered frontier has different probes")
    prove(tickets == plan["tickets"] and not stream.readline(), "ticket denominator")
    return {
        "schema": 1,
        "uncompressed_sha256": h.hexdigest(),
        "tickets": tickets,
        "statuses": statuses,
        "ids_totals": totals,
        "ids_pairs": paired,
        "ids_families": family_totals,
    }


def run(binary, directory):
    plan = read_plan()
    prove(not subprocess.check_output(["git", "status", "--porcelain"]), "dirty worktree")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    directory.mkdir(mode=0o700)
    src = directory / "input.tsv"
    target = directory / "output.tsv"
    with src.open("xb") as f:
        for _, case in corpus():
            f.write(line(case))
    prove(sha256(src.read_bytes()).hexdigest() == plan["input_sha256"], "wrong input")
    prove(shutil.disk_usage(directory).free >= (15 << 30) + (32 << 20), "disk guard")
    worker = {"revision": revision, "sha256": sha256(binary.read_bytes()).hexdigest()}
    (directory / "worker.json").write_text(json.dumps(worker, sort_keys=True) + "\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "WDBENCH"))}
    env.update(WDBENCH_FLOW_INPUT=str(src), WDBENCH_FLOW_OUTPUT=str(target), RAYON_NUM_THREADS="1")
    with (directory / "worker.log").open("xb") as log:
        subprocess.run(
            [
                binary,
                "--ignored",
                "--exact",
                "--test-threads=1",
                "--nocapture",
                "component::flow::physical::registered",
            ],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    with target.open("rb") as f:
        result = verify(f)
    result["worker"] = worker
    with (directory / "physical.tsv.gz").open("xb") as f:
        f.write(gzip.compress(target.read_bytes(), mtime=0))
    with (directory / "physical-summary.json").open("x") as f:
        print(json.dumps(result, sort_keys=True, indent=2), file=f)
    print(result["tickets"], "tickets verified")


def replay():
    published = json.loads((ARTIFACTS / "physical-summary.json").read_bytes())
    worker = published.pop("worker")
    prove(
        len(bytes.fromhex(worker["revision"])) == 20 and len(bytes.fromhex(worker["sha256"])) == 32,
        "invalid worker identity",
    )
    with gzip.open(ARTIFACTS / "physical.tsv.gz", "rb") as f:
        prove(verify(f) == published, "physical summary differs")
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
