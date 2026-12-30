"""Small source-only, ledger and historical checks. Never opens a graph or sidecar."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release
import replay


def check_stdout(script, wanted, arguments=()):
    command = [sys.executable, "-IBS", "-Werror", release.CORE / script, *arguments]
    result = subprocess.run(command, check=True, capture_output=True)
    if result.stderr or result.stdout != release.checked(release.CORE / wanted, 8192):
        raise ValueError("historical output mismatch " + script)


def controls(history):
    # A new worker digest is valid only under the matching local build. All other
    # bytes, including whitespace and both page accounts, are deterministic.
    fixture_worker = sha256(b"synthetic local build").hexdigest()
    for mode in replay.EXPECTED:
        raw = replay.historical(history / (mode + "01"), mode)
        replay.compare(raw, mode, release.WORKER)
        simulated = raw.replace(release.WORKER.encode(), fixture_worker.encode())
        replay.compare(simulated, mode, fixture_worker)
        old = json.loads(simulated)
        old["totals"]["checked"] += 1
        changed = json.dumps(old, sort_keys=True, indent=2).encode() + b"\n"
        other = "weave" if mode == "adaptive" else "adaptive"
        for bad, kind, pin in [
            (changed, mode, fixture_worker),
            (raw, other, release.WORKER),
            (simulated, mode, release.WORKER),
            (simulated + b" ", mode, fixture_worker),
        ]:
            try:
                replay.compare(bad, kind, pin)
            except ValueError:
                pass
            else:
                raise RuntimeError("accepted mutation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage", type=Path, help="copy original acquisition to a fresh directory"
    )
    parser.add_argument(
        "--native", type=Path, help="check native build.sh test outputs and binary hash"
    )
    parser.add_argument(
        "--coarse", type=Path, help="read the small coarse evidence ledgers"
    )
    parser.add_argument("--seal", help="optional fresh acquisition verified.json hash")
    parser.add_argument(
        "--history",
        type=Path,
        help="historical evidence directory with both *01 subdirectories",
    )
    args = parser.parse_args()
    if args.seal and not args.coarse:
        parser.error("--seal requires --coarse")
    os.umask(0o077)
    files = release.files()
    release.native_history()
    if args.coarse:
        replay.source(args.coarse, args.seal or replay.ORIGINAL)
    check_stdout("budget.py", "budget.json", [args.coarse] if args.coarse else [])
    check_stdout("oracle.py", "oracle.json")
    sys.path.insert(0, str(release.ROOT / "proof"))
    import segments

    observed = json.dumps(segments.tests(), sort_keys=True, indent=2).encode() + b"\n"
    if observed != release.checked(release.ROOT / "proof/direct.json", 8192):
        raise ValueError("grouped inversion control")
    print(
        "Verified the acquisition sources, byte ceilings, native test history and two small oracles."
    )
    if args.history:
        controls(args.history)
        print(
            "Verified the recorded weave and adaptive receipts and eight mutation controls."
        )
    if args.native:
        print("Verified fresh native tests for worker", release.native(args.native))
    if args.stage:
        print("Restored package", release.stage(args.stage, files))


if __name__ == "__main__":
    main()
