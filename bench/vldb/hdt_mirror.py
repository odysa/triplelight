"""Freeze two Linux releases and audit one chronological ABBA import panel."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import hdt_gates as gates
import hdt_layout as build
import hdt_layout_check as check
from hdt_layout import HERE, require, sha256
from storage import boot_id

ORDER = ("main", "integrated", "integrated", "main")
TOOLS = ("triplelight-import-hdt", "triplelight", "wdbench-ids")
PROTOCOL = (
    "hdt_mirror.py",
    "hdt_gates.py",
    "hdt_workers.sh",
    "hdt_layout.py",
    "hdt_layout_check.py",
    "layout_trials.py",
    "verify_frames.py",
    "check_packed.py",
    "storage.py",
    "cgroup_v2.py",
    "run_queries.py",
    "wdbench/variant.json",
    "wdbench/run.py",
    "wdbench/prepare.py",
    "wdbench/worker.py",
)
REGISTRATION = "hdt-mirror-v2"


def policy(releases, boot, driver):
    require(re.fullmatch("[0-9a-f]{40}", driver) and re.fullmatch("[0-9a-f-]{36}", boot), "identity")
    require(set(releases) == set(ORDER), "wrong releases")
    for tool in TOOLS:
        require(
            releases["main"]["bins"][tool] != releases["integrated"]["bins"][tool],
            f"identical releases for {tool}",
        )
    require(releases["main"]["revision"] != releases["integrated"]["revision"], "identical commits")
    for rel in releases.values():
        require(re.fullmatch("[a-f0-9]{40}", rel["revision"]), "missing release revision")
        require(set(rel["bins"]) == set(TOOLS), "partial release")
        for value in list(rel["bins"].values()) + [rel["tar_sha256"]]:
            require(re.fullmatch("[a-f0-9]{64}", value), "missing artifact hash")
    return dict(
        schema=REGISTRATION,
        io_meter=build.METER,
        releases=releases,
        boot=boot,
        driver=driver,
        order=list(ORDER),
        limits=gates.LIMITS,
        reference=gates.JENA,
        trials=[list(name for name, *_ in gates.schedule(arm, i >= 2)) for i, arm in enumerate(ORDER)],
        protocol={name: sha256(HERE / name) for name in PROTOCOL},
        construction={key: build.env_for(key) for key in sorted(set(ORDER))},
        low_space=build.LOW_SPACE,
        soft_cap=build.SOFT_CAP,
        timeout=build.TIMEOUT,
    )


def instrument(release):
    return {tool: sha256(release / tool) for tool in TOOLS}


def register(root, boot, driver):
    releases = {}
    for arm in sorted(set(ORDER)):
        folder = root / "bin" / arm
        revision, digest = (root / f"{arm}.ready").read_text().split()
        releases[arm] = dict(bins=instrument(folder), revision=revision, tar_sha256=digest)
    gates.save(root / "protocol.json", policy(releases, boot, driver))


def read_policy(root, digest):
    plan = root / "protocol.json"
    require(sha256(plan) == digest, "registration drift")
    raw = gates.read(plan)
    require(policy(raw["releases"], raw["boot"], raw["driver"]) == raw, "changed trial or scripts")
    require(sha256(root / "reference.json") == gates.JENA, "reference changed")
    return raw


def slot(root, i):
    require(0 <= i < len(ORDER), "slot")
    return root / f"arm-{i + 1}"


def match(report, arm, plan):
    require(report["format"] == build.BLOCKS and report.get("io_meter") == plan["io_meter"] == build.METER,
            "different block meter")
    require(report["arm"] == arm and report["boot"] == plan["boot"], "wrong attempt")
    release = plan["releases"][arm]
    require(report["revision"] == release["revision"], "source revision")
    for tool in TOOLS[:2]:
        require(report["binaries"][tool] == release["bins"][tool], "executable")
    for name, value in report["scripts"].items():
        require(plan["protocol"][name] == value, "script drift")


def inspect(root, i, plan):
    directory = slot(root, i)
    report, metrics = check.inspect(directory)
    match(report, ORDER[i], plan)
    results, end = gates.verify(directory, ORDER[i], i >= 2, plan["releases"], root / "reference.json")
    return dict(build=metrics, gates=results, begin_ns=report["build"]["start_ns"], end_ns=end)


def run(root, i, plan, base):
    arm = ORDER[i]
    directory = slot(root, i)
    bins = root / "bin"

    def stable():
        require(boot_id() == plan["boot"], "different boot")
        for name, rel in plan["releases"].items():
            require(instrument(bins / name) == rel["bins"], "wrong release")

    stable()
    require(not directory.exists(), "would reuse an attempt")
    print(f"import {i + 1} {arm}", flush=True)
    subprocess.run(
        [
            sys.executable,
            "-B",
            HERE / "hdt_layout.py",
            arm,
            bins / arm,
            base / "wdbench.hdt",
            base / "store",
            directory,
            "--io-meter",
            plan["io_meter"],
            "--revision",
            plan["releases"][arm]["revision"],
        ],
        check=True,
    )
    report, _ = check.inspect(directory)
    match(report, arm, plan)
    gates.execute(directory, base, bins, arm, i >= 2, root / "reference.json")
    stable()
    gates.save(directory / "result.json", inspect(root, i, plan))


def replay(root, indices, plan, panel):
    reduced = []
    end = 0
    for i in indices:
        result = inspect(root, i, plan)
        require(result["begin_ns"] > end, "next build overlaps query gates")
        require(result == gates.read(slot(root, i) / "result.json"), "changed report")
        end = result["end_ns"]
        reduced.append(result)
    if panel:
        rows = check.compare([slot(root, i) for i in indices], True, plan["releases"]["main"]["revision"])
        require(rows == [r["build"] for r in reduced], "panel and single-arm metrics differ")
    return reduced


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    modes = p.add_subparsers(dest="action", required=True)
    freeze = modes.add_parser("register")
    freeze.add_argument("boot")
    freeze.add_argument("driver")
    for name in ("run", "verify", "panel"):
        op = modes.add_parser(name)
        op.add_argument("digest")
        if name != "panel":
            op.add_argument("ordinal", choices=range(1, 5), type=int)
        if name == "run":
            op.add_argument("base", type=Path)
    args = p.parse_args()
    root = args.root.resolve()
    if args.action == "register":
        register(root, args.boot, args.driver)
    else:
        plan = read_policy(root, args.digest)
        if args.action == "run":
            run(root, args.ordinal - 1, plan, args.base.resolve())
        else:
            panel = args.action == "panel"
            indices = range(len(ORDER)) if panel else [args.ordinal - 1]
            print(json.dumps(replay(root, indices, plan, panel), indent=2, sort_keys=True))
