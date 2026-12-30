"""Static source and synthetic checks, optionally followed by numerical replay."""
import argparse
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore as r


def rejects(fn, *args):
    try:
        fn(*args)
    except (KeyError, ValueError, OSError):
        return 1
    raise ValueError("invalid fixture was accepted")


def static(pin):
    packet = r.read(pin)
    raw = r.programs(packet)
    for name, body in raw.items():
        if name.endswith(".py"):
            compile(body, name, "exec")
    bad = 0
    for key in [r.FORWARD+"/main.rs", r.REVERSE+"/seg.rs", r.WIRE+"/src/decode.rs",
                r.DRIVER+"/gate.py", r.DRIVER+"/SHA256SUMS", *sorted(r.TRIM)]:
        member = r.stored(key)
        bad += rejects(r.programs, packet | {member:packet[member]+b"\n"})
    for name in ("../escape", "/absolute", "file//sub", "dir/.", "f\nr"):
        bad += rejects(r.valid_key, name)
    bad += rejects(r.entries, packet["SOURCE.sha256"]*2)
    bad += rejects(r.programs, packet | {"extra":b"x\n"})
    for body in (b"eof\n\n", b"space \n", b" \tindent\n", b"<<<<<<< test\n"):
        bad += rejects(r.portable, body)
    return raw, bad


def invoke(program, *args):
    saved = sys.argv
    try:
        sys.argv = list(map(str, (program,*args)))
        result = io.StringIO()
        with redirect_stdout(result):
            info = runpy.run_path(sys.argv[0], run_name="__main__")
        return info, result.getvalue().encode()
    finally:
        sys.argv = saved


def dry_run(raw):
    with TemporaryDirectory() as work:
        tree = r.export(raw, Path(work)/"source")
        r.need(all(r.small(tree/k) == b for k,b in raw.items()), "stage fidelity")
        rejects(r.export, raw, tree)
        ctl = tree/r.DRIVER
        checks, _ = invoke(ctl/"tests.py", tree/r.REVERSE)
        from common import SOURCES, verify, KIT, schedule
        for role, rel in (("forward", r.FORWARD), ("reverse", r.REVERSE), ("wire", r.WIRE)):
            r.need(SOURCES[role] == r.PINS[rel], "implicit dependency")
            verify(tree/rel, r.PINS[rel], KIT)
        verify(ctl, r.PINS[r.DRIVER], KIT)
        proof = checks["data"]
        declined = checks["BAD"]
        r.need(declined == 29 and len(schedule("time")) == 12, "controller checks")
        _, body = invoke(tree/r.WIRE/"mini.py")
        r.need(body == raw[r.WIRE+"/mini.txt"], "wire vectors")
        return dict(driver_rejections=declined, frames=proof["totals"]["predicates"],
                    synthetic_q11=proof["totals"]["answer"], tiny_algebraic_matrices=12)


def public_replay(args):
    # Separate process namespace for the actual frozen receipt replayer.
    # The caller of this function must have authenticated the source first.
    import subprocess
    folder = args.evidence.resolve(strict=True)
    command = [sys.executable, "-IBS", "-Werror", str(r.ROOT/r.DRIVER/"gate.py"),
               "replay", r.PINS[r.DRIVER], str(folder), args.evidence_pin]
    child = subprocess.run(command, capture_output=True)
    if child.stderr:
        sys.stderr.buffer.write(child.stderr)
    r.need(child.returncode == 0 and not child.stderr, "replayer refused evidence")
    data = json.loads(child.stdout)
    r.need(data["acquire"] == args.acquire_pin and data["time"] == args.time_pin and
           data["release"] == args.evidence_pin and data["calls"] == 36 and
           data["frames"] == {"tiny":521,"real":8604}[args.profile], "evidence identity")
    return data


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--pin", required=True)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--evidence-pin")
    cli.add_argument("--acquire-pin")
    cli.add_argument("--time-pin")
    cli.add_argument("--profile", choices=("real","tiny"), default="real")
    args = cli.parse_args()
    evidence = [args.evidence, args.evidence_pin, args.acquire_pin, args.time_pin]
    r.need(all(evidence) or not any(evidence), "all four evidence arguments required")
    raw, bad = static(args.pin)
    report = dict(kit=args.pin, recovered=len(raw), source_rejections=bad,
                  **dry_run(raw))
    if args.evidence:
        report["evidence"] = public_replay(args)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    r.need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
           and sys.version_info[:2] in ((3,12),(3,14)), "use CPython 3.12 or 3.14 -IBS")
    os.umask(0o077)
    main()
