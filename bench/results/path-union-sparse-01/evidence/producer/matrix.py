"""Private, serial six-arm registration. Refuse to overwrite a registration or repeat a run."""

import argparse
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as p
from suite import digest, require, wire

ROOT = p.HERE
PROFILES = ("small", "expanded", "control32", "pressure32", "control40", "pressure40",
            "boundary64", "boundary2", "boundary1", "guard1")
ASSIGNED = 8_760
ADVERSARY = 60
PYTHON = [sys.executable, "-IBS", "-Werror"]


def store(path, data):
    with path.open("xb") as out:
        out.write(data)


def checksums(mapping):
    return "".join(f"{mapping[k]}  {k}\n" for k in sorted(mapping)).encode()


def verify_kit():
    saved = (ROOT / "SHA256SUMS").read_bytes()
    require(saved == checksums(p.manifest()), "kit changed")
    return digest(saved)


def bind(args):
    # Bind a fresh copy to a revised cumulative text patch and matching
    # checkout. Keep the original kit intact, including every earlier pin.
    source, patch = args.source_root.resolve(strict=True), args.patch.resolve(strict=True)
    paths = [line[6:] for line in patch.read_text().splitlines() if line.startswith("+++ b/")]
    require(paths and len(set(paths)) == len(paths), "source list")
    for suffix in ("/cycles/union.rs", "/cycles/union/span/route.rs"):
        require(any(key.endswith(suffix) for key in paths), "expected cumulative routing patch")
    manifest = {}
    needed = {b'"sparse"', b'active_peak', b'depth_peak', b'bucket_peak', b'stack_full'}
    for key in paths:
        path = Path(key)
        require(not path.is_absolute() and ".." not in path.parts and str(path) == key, "source name")
        actual = (source / path).resolve(strict=True)
        require(actual.is_relative_to(source) and actual.is_file(), "source path")
        manifest[key] = p.sha(actual)
        if "/cycles/union" in key and key.endswith(".rs"):
            content = actual.read_bytes()
            needed = {item for item in needed if item not in content}
    require(not needed, "missing sparse treatment or trace counters")
    bindings = {
        "PATCH.sha256": checksums({"treatment.diff": p.sha(patch)}),
        "SOURCE.sha256": checksums(manifest),
    }
    if args.source_manifest:
        require(args.source_manifest.read_bytes() == bindings["SOURCE.sha256"], "source manifest drift")
    dest = args.out.resolve()
    require(not dest.is_relative_to(ROOT), "bind into a separate directory")
    dest.mkdir(mode=0o700)
    hashes = {}
    for name in p.manifest():
        target = dest / name
        target.parent.mkdir(exist_ok=True)
        if name in bindings:
            store(target, bindings[name])
        else:
            shutil.copyfile(ROOT / name, target)
        hashes[name] = p.sha(target)
    store(dest / "SHA256SUMS", checksums(hashes))
    print(p.sha(dest / "SHA256SUMS"))


def matrix(adversary=False):
    profiles = ("adversary",) if adversary else PROFILES
    assigned = ADVERSARY if adversary else ASSIGNED
    name = "adversary.tsv" if adversary else "profiles.tsv"
    with (ROOT / name).open() as file:
        entries = list(csv.DictReader(file, delimiter="\t"))
    require(tuple(row["name"] for row in entries) == profiles, "profile order")
    require(sum(int(row["assigned"]) for row in entries) == assigned, "matrix denominator")
    return entries


def configuration(row):
    cfg = {k: int(row[k]) for k in ("scale", "pressure", "boundary_depth", "memory_mib", "cycles")}
    return dict(**cfg, timeout=10, cache_mib=32, threads=1)


def validate(root, row, pin, bins):
    # Cheap whole-matrix preflight. Each per-profile runner independently
    # regenerates graph, cases, receipts and schedule before live use.
    folder = root / row["name"] / "plan"
    raw = (folder / "plan.json").read_bytes()
    plan = p.read(raw)
    cases = p.read((folder / "cases.json").read_bytes())
    require(pin == digest(raw) and (folder.parent / "pin").read_text() == pin + "\n", "plan pin")
    require(plan["version"] == p.VERSION and plan["kit"] == p.manifest(), "plan kit drift")
    require(plan["config"] == configuration(row), "profile config")
    require(plan["binaries"] == bins, "binary identity")
    require(plan["graph"] == p.sha(folder / "graph.nt"), "registered graph hash")
    if row["name"] == "adversary":
        require(row["graph_sha256"] == "registration", "unexpected challenge digest policy")
    else:
        require(plan["graph"] == row["graph_sha256"], "fixture digest")
    require(plan["cases"] == row["cases_sha256"] == digest(wire(cases)), "cases hash")
    require(plan["triples"] == int(row["triples"]) and len(cases) == int(row["cases"]), "fixture sizes")
    jobs = p.schedule(cases, plan["config"]["cycles"])
    require(wire(jobs) == wire(plan["schedule"]), "schedule")
    require(sum(1 for job in jobs for _ in p.calls(job)) == int(row["assigned"]) == plan["assigned"],
            "assigned calls")


def freeze(args, seal):
    require(sys.maxsize > 2**32, "registration requires a 64-bit target")
    root = args.work.resolve()
    root.mkdir(mode=0o700, exist_ok=True)
    require(not any(root.iterdir()), "fresh empty WORK required")
    bins = p.binaries(args.stock_bin, args.patch_bin)
    entries = []
    for row in matrix(args.adversary):
        d = root / row["name"]
        d.mkdir()
        cfg = configuration(row)
        cmd = PYTHON + [str(ROOT / "runner.py"), "freeze",
                        "--stock-bin", str(args.stock_bin.resolve()),
                        "--patch-bin", str(args.patch_bin.resolve()), "--out", str(d / "plan")]
        for key, value in cfg.items():
            cmd.extend(["--" + key.replace("_", "-"), str(value)])
        with (d / "pin").open("xb") as out, (d / "freeze.err").open("xb") as err:
            subprocess.run(cmd, check=True, stdout=out, stderr=err)
        pin = (d / "pin").read_text().strip()
        validate(root, row, pin, bins)
        entries.append(dict(name=row["name"], pin=pin))
    assigned = ADVERSARY if args.adversary else ASSIGNED
    raw = wire(dict(kit=seal, profiles=entries, assigned=assigned, binaries=bins))
    store(root / "registration.json", raw)
    print(digest(raw))


def collect(args, seal):
    root, step = args.work.resolve(strict=True), args.command
    raw = (root / "registration.json").read_bytes()
    require(digest(raw) == args.seal, "registration pin")
    saved = p.read(raw)
    assigned = ADVERSARY if args.adversary else ASSIGNED
    require(saved["kit"] == seal and saved["assigned"] == assigned, "registration or packet drift")
    entries = list(zip(matrix(args.adversary), saved["profiles"], strict=True))
    for row, entry in entries:
        require(entry["name"] == row["name"], "assignment order")
        validate(root, row, entry["pin"], saved["binaries"])
    if step == "run":
        require(not (root / "report.started").exists(), "already audited")
        for units in saved["binaries"].values():
            for b in units.values():
                require(p.sha(Path(b["path"])) == b["sha"], "binary changed")
    else:
        require((root / "run.started").read_bytes() == raw, "acquisition pin")
        require((root / "run.json").exists() or args.interrupted, "acquisition is not closed")
    store(root / (step + ".started"), raw)
    outcomes, hosts = [], []
    for row, entry in entries:
        d = root / row["name"]
        task = ["runner.py", "run"] if step == "run" else ["report.py"]
        cmd = PYTHON + [str(ROOT / task[0]), *task[1:], "--plan", str(d / "plan"),
                        "--output", str(d / "run"), "--pin", entry["pin"]]
        result = d / ("run.log" if step == "run" else "report.json")
        with result.open("xb") as out, (d / (step + ".err")).open("xb") as err:
            rc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=err).returncode
        store(d / (step + ".rc"), f"{rc}\n".encode())
        current = dict(name=row["name"], rc=rc, assigned=int(row["assigned"]))
        if step == "report" and result.stat().st_size:
            report = p.read(result.read_bytes())
            current.update(coverage=report["coverage"], valid=report["valid"],
                           timing_evidence=report["timing_evidence"])
            start = p.read((d / "run" / "start.json").read_bytes())
            hosts.append({k: v for k, v in start["host"].items() if k != "utc"})
        outcomes.append(current)
        print(row["name"], rc, flush=True)
    uniform = None if step == "run" else len(hosts) == len(entries) and all(h == hosts[0] for h in hosts)
    summary = dict(seal=args.seal, profiles=outcomes, uniform_recorded_host=uniform)
    store(root / (step + ".json"), wire(summary))
    return int(uniform is False or any(item["rc"] for item in outcomes))


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    commands = cli.add_subparsers(dest="command", required=True)
    copy = commands.add_parser("bind")
    for arg in ("source-root", "patch", "out", "source-manifest"):
        copy.add_argument("--" + arg, type=Path, required=arg != "source-manifest")
    first = commands.add_parser("freeze")
    first.add_argument("--adversary", action="store_true")
    for arg in ("work", "stock-bin", "patch-bin"):
        first.add_argument("--" + arg, type=Path, required=True)
    for action in ("run", "report"):
        step = commands.add_parser(action)
        step.add_argument("--work", required=True, type=Path)
        step.add_argument("--seal", required=True)
        step.add_argument("--adversary", action="store_true")
        if action == "report":
            step.add_argument("--interrupted", action="store_true")
    args = cli.parse_args()
    seal = verify_kit()
    if args.command == "bind":
        return bind(args)
    p.require_bound()
    if args.command == "freeze":
        return freeze(args, seal)
    return collect(args, seal)


if __name__ == "__main__":
    sys.exit(main())
