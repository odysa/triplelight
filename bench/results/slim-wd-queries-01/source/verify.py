"""Bind the engine selections to the measured, diagnostic and aborted registrations."""

import argparse
import ast
import csv
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore
from restore import HERE, require

SCHEDULE = ("SOR", "ROS", "OSR", "RSO", "ORS", "SRO")
LEADS = ("embedded", "http", "http", "embedded", "embedded", "http")
COHORTS = (("mini", 36), ("counts", 280))
APIS = ("embedded", "http")


def jobs(diagnostic=False):
    """Generate the original assignment order, retaining the diagnostic's block-zero positions."""
    for suite, length in COHORTS:
        for block, order in enumerate(SCHEDULE):
            for index, mode in enumerate(order, 1):
                if not diagnostic or (block == 0 and mode != "S"):
                    yield suite, length, block, index, mode, LEADS[block]


def check_runs(ref, built, example, runs, failed):
    previous = ref["releases"]["revision5"]["binaries"]
    timed, diag = runs["timed"], runs["diagnostic"]
    require(timed["source"] == {
        "binaries": {
            "stock": {"embedded": built["stock"], "http": previous["clean_http"]},
            "patch": {"embedded": built["rev05"], "http": previous["patched_http"]},
        },
        "nostats_example": example,
        "clean_release": ref["chains"]["clean_release"],
        "rev05_sealed": ref["chains"]["revision5_release"],
        "rev05_diff": ref["revisions"]["revision5"]["sha256"],
    }, "measured executable or source")
    require(diag["source"]["binaries"] == {"patch": {
        "embedded": built["diag02"],
        "http": "c9bd904399e8d1540096c0d9f770848d54696842390dc3cba0008999c72b3012",
    }}, "diagnostic executable")
    for key, label in (("stock", "clean"), ("patch", "patched")):
        require(failed["binaries"][key] == {api: previous[label + "_" + api] for api in APIS},
                "startup binary")
    require(len({r["plan"] for r in (timed, diag, failed)}) == 3, "aliased campaigns")
    require(failed["planned"] == 45504 and failed["completed"] == 0
            and failed["ready"] is False and failed["exit"] == -9, "startup outcome")
    require(failed["cohorts"]["mini"]["statuses"] == {"skipped": 288, "blocked": 4896}
            and failed["cohorts"]["counts"]["statuses"] == {"blocked": 40320}, "lost failure")
    require(runs["policy"] == dict(memory_mib=1024, optimizer_statistics=False,
                                   spill=True, timeout_s=60), "query controls")
    require(runs["controls"] == dict(cache_mib=1024, http_limit_mib=32, ready_timeout=320,
                                     request_timeout=62, threads=4, worker_timeout=900), "worker controls")
    require(set(SCHEDULE) == {"".join(order) for order in itertools.permutations("SOR")}, "arm orders")
    for activation, run in ((False, timed), (True, diag)):
        calls = [2 * n for _, n, *_ in jobs(activation) for _ in range(2 if activation else 4)]
        require(len(calls) == run["workers"] and sum(calls) == run["slots"], "enrollment")
    require(diag["seed"] == 340001 and diag["slots"] == 2528 and timed["slots"] == 45504,
            "diagnostic or timing totals")


def rows(path, selected):
    with path.open("r", encoding="utf8", newline="") as handle:
        return [tuple(r[key] for key in selected.split()) for r in csv.DictReader(handle, delimiter="\t")]


def acquired(path, runs):
    folder = path / "receipts"
    study = json.loads((folder / "study.json").read_bytes())
    timed = runs["timed"]
    require(study["source"] == timed["source"] and study["slots"] == timed["slots"], "timed source")
    for key in ("policy", "controls", "graph", "triples"):
        require(study[key] == runs[key], key)
    for key in ("registration", "frozen", "final", "summary"):
        require(study["sha256"][key] == timed["plan" if key == "registration" else key], key)
    for name, members in runs["images"].items():
        require({k: v["sha256"] for k, v in study["images"][name].items()} == members, "image")
    services, workers = [], []
    for i, (suite, n, block, index, mode, lead) in enumerate(jobs()):
        services.append((str(i), suite, str(block), str(index), mode, lead, str(8*n), "0"))
        for api in APIS if lead == "embedded" else reversed(APIS):
            for phase in ("cold", "reopen"):
                workers.append((str(len(workers)), str(i), api, phase, "0", str(2*n)))
    require(rows(folder / "services.tsv", "job suite block position arm lead slots rc") == services,
            "timed schedule")
    require(rows(folder / "workers.tsv", "worker job api condition stats_files completed") == workers,
            "timed workers")


def activated(path, diag):
    # Read constant assignments as data. Never execute another campaign's driver.
    bindings = {}
    for node in ast.parse((path / "rebuild.py").read_bytes()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", None)
            if name in ("PLAN", "FINAL", "BINARIES"):
                require(name not in bindings, "duplicate pin")
                bindings[name] = ast.literal_eval(node.value)
    require(bindings == dict(PLAN=diag["plan"], FINAL=diag["final"],
                             BINARIES=diag["source"]["binaries"]["patch"]), "activation pins")
    workers = []
    for suite, n, _, _, mode, _ in jobs(True):
        reuse = "1" if mode == "R" else "0"
        for api in APIS:
            workers.append((suite, "0", "reuse" if mode == "R" else "offsets", api,
                            reuse, reuse, "1", str(2*n)))
    require(rows(path / "workers.tsv", "suite block arm api requested enabled worker_ok events")
            == workers, "activation workers")


def aborted(path, failed, release):
    folder = path / "receipts"
    study = json.loads((folder / "study.json").read_bytes())
    audit = json.loads((folder / "audit.json").read_bytes())
    require(study["registration_sha256"] == failed["plan"] and study["binaries"] == release,
            "failed registration")
    require(audit["cohorts"] == failed["cohorts"], "failed assignments")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=restore.BASE, help="sibling directory source")
    parser.add_argument("--repository", type=Path, help="full Git clone with both base commits")
    parser.add_argument("--export", nargs=2, metavar=("SELECTION", "NEW_DIR"),
                        help="one of " + ", ".join(restore.VARIANTS))
    parser.add_argument("--acquisition", type=Path, help="public timing packet")
    parser.add_argument("--activation", type=Path, help="public diagnostic packet")
    parser.add_argument("--startup", type=Path, help="public startup failure packet")
    args = parser.parse_args()
    if args.export and (not args.repository or args.export[0] not in restore.VARIANTS):
        parser.error("--export requires a known selection and --repository")
    restore.seal(HERE, "SHA256SUMS")
    ref, built, example = restore.build(args.source, args.repository, args.export)
    runs = json.loads((HERE / "run.json").read_bytes())
    failed = json.loads((HERE / "startup.json").read_bytes())
    check_runs(ref, built, example, runs, failed)
    if args.acquisition:
        acquired(args.acquisition, runs)
    if args.activation:
        activated(args.activation, runs["diagnostic"])
    if args.startup:
        aborted(args.startup, failed, ref["releases"]["revision5"]["binaries"])
    scope = "Git trees and inventories" if args.repository else "inventories only"
    checks = [key for key in ("acquisition", "activation", "startup") if getattr(args, key)]
    print(f"Six source selections verified ({scope}).")
    print("45,504 timed slots, 2,528 diagnostic slots, no answers in previous registration.")
    if checks:
        print("Evidence bindings checked for " + ", ".join(checks) + ".")


if __name__ == "__main__":
    main()
