"""Explicitly register, acquire or audit new private runs from a bound driver."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare
import protocol as p

PANELS = "ABCD"


def call(work, script, *args):
    return [sys.executable, "-IBS", "-Werror", str(work / "driver" / script), *map(str, args)]


def freeze(work, kit):
    def flags(role):
        folder = work / role
        manifest = folder / "SHA256SUMS"
        prefix = "--build" if role == "candidate" else "--stock"
        return ["--" + role, folder / "target/release", prefix + "-manifest", manifest,
                prefix + "-pin", p.file_hash(manifest)]

    plans = {}
    common = None
    for name in PANELS:
        root = work / name
        cmd = call(work, "run.py", "freeze", root, "--base", work / "base", "--kit", kit,
                   "--panel", name, "--blocks", 8, *flags("candidate"),
                   *(flags("stock") if name == "A" else []))
        plans[name] = subprocess.check_output(cmd).decode().strip()
        plan = p.read(root / "plan.json", plans[name])
        binding = [plan["host"], plan["snapshot"], plan["builds"]["candidate"]]
        p.check(common is None or common == binding, "mixed registrations")
        common = binding
    print(p.save(work / "registration.json", dict(plans=plans, kit=kit)))


def acquire(work, name, plan):
    cmd = call(work, "run.py", "acquire", work / name, "--pin", plan, "--exclusive")
    log = work / (name + ".stdout")
    with log.open("xb") as out, (work / (name + ".stderr")).open("xb") as err:
        rc = subprocess.run(cmd, stdout=out, stderr=err).returncode
    with (work / (name + ".rc")).open("x") as result:
        result.write(f"{rc}\n")
    lines = log.read_bytes().splitlines()
    if lines and lines[-1].startswith(b"close SHA-256 "):
        close = lines[-1].split()[-1].decode()
        p.read(work / name / "close.json", close)
        print(close)
    raise SystemExit(rc if rc >= 0 else 128-rc)


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    cmds = ap.add_subparsers(required=True, dest="op")
    cmds.add_parser("freeze")
    for op in ("acquire", "audit"):
        sub = cmds.add_parser(op)
        sub.add_argument("panel", choices=PANELS)
        sub.add_argument("--pin", required=True)
        if op == "acquire":
            sub.add_argument("--exclusive", action="store_true", required=True)
        else:
            sub.add_argument("--close")
            sub.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    work = args.work.resolve(strict=True)
    prepare.original()
    kit = prepare.check_driver(work)
    if args.op == "freeze":
        freeze(work, kit)
        return
    reg = p.read(work / "registration.json", args.pin)
    p.check(reg["kit"] == kit and set(reg["plans"]) == set(PANELS), "registration roster")
    name = args.panel
    plan = reg["plans"][name]
    doc = p.read(work / name / "plan.json", plan)
    p.check(doc["panel"] == name and doc["kit"] == kit, "plan assignment")
    if args.op == "acquire":
        acquire(work, name, plan)
    cmd = call(work, "audit.py", work / name, "--pin", plan, "--out", args.out)
    if args.close:
        cmd.extend(["--close", args.close])
    raise SystemExit(subprocess.run(cmd).returncode)


if __name__ == "__main__":
    main()
