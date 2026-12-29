"""Register once, gate on separate diagnostic workers and re-grade private captures."""
import argparse
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
from time import monotonic_ns

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import collect
import protocol as p
from protocol import require


def specification():
    schedule = sorted(p.jobs(), key=lambda x: x["phase"] == "timed")
    return dict(version=p.VERSION, kit=p.kit(), head=p.HEAD, trees=p.TREES,
                selectors=p.ARM, settings=p.SETTINGS,
                inputs=p.DATABASES, references=p.references(), schedule=schedule)


def file(path):
    path = path.resolve(strict=True)
    return dict(file=str(path), sha=p.digest(path))


def executables(root):
    values = {api:file(root/name) for api,name in p.APIS.items()}
    for row in values.values():
        require(os.access(row["file"],os.X_OK), "binary permissions")
    return values


def bindings(plan):
    binding = plan["candidate"]
    require(re.fullmatch(r"[a-f0-9]{40}", binding["tree"])
            and re.fullmatch(r"[a-f0-9]{64}", binding["patch_sha"])
            and plan["patch"]["sha"] == binding["patch_sha"], "wrong candidate identity")
    require({api:v["sha"] for api,v in plan["stock"].items()} == p.STOCK, "wrong 427 binaries")
    require(set(plan["trial"]) == set(p.APIS), "trial API set")
    require(len({row["sha"] for variant in ("stock","trial") for row in plan[variant].values()}) == 4,
            "unexpected shared binary")


def freeze(args):
    work = args.work
    plan = specification()
    patch = file(args.patch)
    require(patch["sha"] == args.patch_sha, "unexpected patch digest")
    plan.update(work=str(work), kit_path=str(p.HERE), stock=executables(args.stock),
                trial=executables(args.trial), patch=patch, history=list(map(file,args.history)),
                candidate=dict(tree=args.trial_tree, patch_sha=args.patch_sha))
    bindings(plan)
    bases = {}
    for suite in p.DATABASES:
        root = getattr(args,suite).resolve(strict=True)
        collect.image(root, suite)
        bases[suite] = str(root)
    plan["bases"] = bases
    work.mkdir(mode=0o700)
    record = work / "registration.json"
    p.write(record,plan)
    print(p.digest(record))


def load(work, seal):
    record = work / "registration.json"
    require(p.digest(record) == seal, "registration")
    plan = p.read(record)
    bindings(plan)
    for key, expected in specification().items():
        require(p.wire(expected) == p.wire(plan[key]), f"registration drift {key}")
    return plan


def host():
    if sys.platform == "darwin":
        raw = subprocess.check_output(["/usr/sbin/sysctl","-n","kern.bootsessionuuid"],timeout=5)
    elif sys.platform == "linux":
        raw = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    else:
        raise ValueError("requires a 64-bit macOS or Linux host")
    u = os.uname()
    return dict(boot=p.sha256(raw).hexdigest(), kernel=u.release, system=u.sysname, machine=u.machine,
                cpus=os.cpu_count(), python=sys.version)


def identities(plan):
    rows = [plan["patch"], *plan["history"], *plan["stock"].values(), *plan["trial"].values()]
    for row in rows:
        require(file(Path(row["file"])) == row, "program or provenance drift")


def captures(plan, work, timed):
    out = work / "captures"
    require(not out.is_symlink(), "capture symlink")
    require({x.name for x in out.iterdir()} <= {j["name"] for j in plan["schedule"]}, "extra folder")
    return {j["name"]:p.seal(out / j["name"]) for j in plan["schedule"]
            if (j["phase"]=="timed") == timed and (out/j["name"]).is_dir()}


def acquire(args, plan, timed):
    work = args.work
    require(str(work) == plan["work"] and str(p.HERE) == plan["kit_path"], "moved live trial")
    identities(plan)
    machine = host()
    stage = "timed" if timed else "validation"
    if timed:
        first, start = replay(args,plan,False)
        require(first["qualified"] and start["machine"] == machine, "validation gate or boot drift")
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    base = work / "scratch"
    state = dict(seal=args.seal, machine=machine, validation=args.validation if timed else None,
                 enter_ns=monotonic_ns())
    p.write(work / (stage+".start"),state)
    if not timed:
        (work/"captures").mkdir()
        base.mkdir()
    for suite, source in plan["bases"].items():
        if not timed:
            collect.image(Path(source),suite)
            collect.clone(Path(source),base/suite,suite)
        else:
            collect.image(base/suite,suite)
    for job in plan["schedule"]:
        if (job["phase"] == "timed") == timed:
            print(job["name"],file=sys.stderr,flush=True)
            collect.session(plan,work,job)
    for suite in plan["bases"]:
        collect.image(base/suite,suite)
    identities(plan)
    require(host() == machine, "changed host")
    require(p.kit() == plan["kit"], "changed kit")
    receipt = work / (stage+".json")
    state.update(leave_ns=monotonic_ns(), captures=captures(plan,work,timed))
    p.write(receipt,state)
    print(p.digest(receipt),flush=True)
    grade = audit.review(plan,work,timed)
    print(stage,dict(grade["statuses"]), "qualified", grade["qualified"], file=sys.stderr)
    if timed and grade["q4"] != first["q4"]:
        return 2
    return code(grade)


def code(result):
    return 0 if result["strict"] else 1 if result["qualified"] else 2


def replay(args,plan,timed):
    work = args.work
    stage = "timed" if timed else "validation"
    root = work / (stage+".json")
    seal = args.receipt if timed else args.validation
    state = None
    if seal:
        require(p.digest(root) == seal, f"{stage} receipt")
        state = p.read(root)
        require(state["seal"] == args.seal and state["captures"] == captures(plan,work,timed),
                "unbound or changed capture")
        require(state["validation"] == (args.validation if timed else None), "changed validation")
        require({k:v for k,v in state.items() if k not in ("leave_ns","captures")} ==
                p.read(work/(stage+".start")), "stage record")
        require(state["enter_ns"] < state["leave_ns"], "stage clock")
    result = audit.review(plan,work,timed)
    if state and result["qualified"]:
        require(all(state["enter_ns"] < s["end"]["start_ns"] < s["end"]["exit_ns"] < state["leave_ns"]
                    for s in result["sessions"]), "worker outside stage")
    if not seal:
        result.update(qualified=False,strict=False)
        result["issues"].append("unsealed or interrupted stage")
    return result,state


def report(args,plan):
    diagnosis, first = replay(args,plan,False)
    report = dict(seal=args.seal, validation=args.validation, receipt=args.receipt,
                  version=p.VERSION, candidate=plan["candidate"], kit=plan["kit"], diagnostic=diagnosis,
                  qualified=diagnosis["qualified"],strict=diagnosis["strict"])
    if args.receipt or (args.work / "timed.start").exists():
        timing,last = replay(args,plan,True)
        report.update(timing=timing)
        if first and last:
            require(first["machine"] == last["machine"] and first["leave_ns"] < last["enter_ns"],
                    "host change or overlap")
        if timing["q4"] != diagnosis["q4"]:
            timing["issues"].append("Q4 drift since diagnostics")
            timing.update(qualified=False,strict=False)
        report.update(qualified=timing["qualified"] and diagnosis["qualified"],
                      strict=timing["strict"] and diagnosis["strict"])
        if report["qualified"]:
            report["effects"] = audit.effects(timing)
    report["planned"] = sum(len(p.calls(j)) for j in plan["schedule"])
    report["pending_or_blocked"] = report["planned"] - sum(
        report[group]["assigned"] - report[group]["statuses"]["blocked"]
        for group in ("diagnostic","timing") if group in report)
    sys.stdout.buffer.write(p.wire(report))
    return code(report)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("calibrate")
    f = commands.add_parser("freeze")
    for option in ("work","stock","trial","patch","bsbm","bi11"):
        f.add_argument("--"+option, type=Path, required=True)
    f.add_argument("--patch-sha", required=True)
    f.add_argument("--trial-tree", required=True)
    f.add_argument("--history",type=Path,action="append",default=[])
    for command in ("validate","run","report"):
        x = commands.add_parser(command)
        x.add_argument("--work", type=Path,required=True)
        x.add_argument("--seal",required=True)
        if command != "validate":
            x.add_argument("--validation",required=command=="run")
        if command == "report":
            x.add_argument("--receipt")
    a = cli.parse_args()
    if a.action=="calibrate":
        sys.stdout.buffer.write(p.wire(specification()))
        return 0
    a.work = a.work.resolve()
    if a.action=="freeze":
        return freeze(a)
    plan = load(a.work,a.seal)
    if a.action=="report":
        return report(a,plan)
    return acquire(a,plan,a.action=="run")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
