"""Verify offline by default through the verify subcommand. Capture is explicit."""
import argparse
from functools import partial
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zlib

if __name__ == "__main__" and not __package__:
    package = Path(__file__).resolve().parent
    sys.path.insert(0, str(package.parent))
    __package__ = package.name

from .deferred import check_driver, compare, layout, name, verify_bundle
from .projection import Invalid, check
from .release import (_STREAM_LIMIT, _TEST, _read, _verify_streams, build_identity,
                      canonical, verify)
from .verify import FILES, decode


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _check_binary(path, build):
    check(not path.is_symlink() and path.is_file(), "release executable")
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    check(digest == build["binary_sha256"], "unexpected release executable")


def _record(build, raw, bundle):
    hashes, summary = _verify_streams(raw)
    archive = gzip.compress(raw["meters"], compresslevel=9, mtime=0)
    receipt = canonical({"version": 1, "build": build, "streams": hashes,
                         "gzip_sha256": _sha(archive)})
    bundle.mkdir()
    (bundle / "meters.jsonl.gz").write_bytes(archive)
    (bundle / "receipt.json").write_bytes(receipt)
    return {"status": "candidate-awaiting-review", "receipt_sha256": _sha(receipt),
            "build_sha256": _sha(canonical(build)), **summary}


def _check_test_output(output, returncode):
    check(returncode == 0, "native test failed")
    success = ("test " + _TEST + " ... ok").encode()
    check(output.splitlines().count(success) == 1, "missing exact native test")
    check(b"test result: ok. 1 passed; 0 failed; 0 ignored;" in output,
          "native test cardinality")


def capture(args):
    """Run only a prebuilt executable bound by an independently trusted build pin."""
    build = decode(_read(args.build, 16 << 10))
    build_identity(build, args.revision, args.build_pin)
    _check_binary(args.binary, build)
    binary = args.binary.resolve(strict=True)
    args.directory.mkdir()
    attempt = args.directory.resolve(strict=True)
    packed = getattr(args, "packed", False)
    if packed or getattr(args, "deferred", False):
        check_driver(build, packed)
        arms = {}
        for arm, streams in layout(packed).items():
            folder = attempt / arm
            folder.mkdir()
            arms[arm] = _execute(binary, build, folder, arm, streams)
        return _record_matrix(build, arms, attempt / "bundle", packed=packed)
    raw = _execute(binary, build, attempt)
    return _record(build, raw, attempt / "bundle")


def _record_matrix(build, arms, bundle, *, packed=False):
    summary = compare(arms, packed=packed)
    bundle.mkdir()
    archives = {}
    for arm, streams in arms.items():
        for key, raw in streams.items():
            blob = gzip.compress(raw, compresslevel=9, mtime=0)
            filename = name(arm, key)
            (bundle / filename).write_bytes(blob)
            archives[filename] = {"bytes": len(blob), "sha256": _sha(blob),
                                  "uncompressed_bytes": len(raw)}
    receipt = canonical({"version": 3 if packed else 2, "build": build, "archives": archives})
    (bundle / "receipt.json").write_bytes(receipt)
    return {"status": "candidate-awaiting-review", "receipt_sha256": _sha(receipt),
            "build_sha256": _sha(canonical(build)), **summary}


def _execute(binary, build, attempt, arm=None, streams=FILES):
    _check_binary(binary, build)
    raw_dir = attempt / "raw"
    env = {"TL_COMPOSITE_OUT": str(raw_dir), "TMPDIR": str(attempt), "LC_ALL": "C"}
    if arm and arm.startswith("plain."):
        env["TL_COMPOSITE_NO_TRACE"] = "1"
        arm = arm.removeprefix("plain.")
    if arm == "packed":
        env["TL_CRJ_PENDING"] = "packed"
        arm = "opposite"
    if arm is not None:
        env["TL_COMPOSITE_SCHEDULE"] = arm
    command = [str(binary), "--ignored", "--exact", _TEST, "--test-threads=1",
               "--color", "never"]
    result = subprocess.run(command, cwd=attempt, capture_output=True,
                            env=env)
    (attempt / "stdout").write_bytes(result.stdout)
    (attempt / "stderr").write_bytes(result.stderr)
    (attempt / "exit").write_text(str(result.returncode) + "\n")
    _check_binary(binary, build)
    _check_test_output(result.stdout, result.returncode)
    names = {k + ".jsonl" for k in streams}
    check({p.name for p in raw_dir.iterdir()} == names, "capture inventory")
    raw = {k: _read(raw_dir / (k + ".jsonl"), _STREAM_LIMIT) for k in streams}
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("verify", "capture"):
        command = commands.add_parser(name)
        command.add_argument("directory", type=Path)
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--deferred", action="store_true", help="check all three schedules")
        mode.add_argument("--packed", action="store_true", help="also pair both pending layouts")
        command.add_argument("--revision", required=True)
        command.add_argument("--build-pin", required=True)
        if name == "verify":
            command.add_argument("--receipt-pin", required=True)
        else:
            command.add_argument("--build", required=True, type=Path)
            command.add_argument("--binary", required=True, type=Path)
    args = parser.parse_args()
    try:
        verify_capture = partial(verify_bundle, packed=args.packed) if args.deferred or args.packed else verify
        result = (capture(args) if args.command == "capture" else
                  verify_capture(args.directory, args.revision, args.build_pin, args.receipt_pin))
    except Invalid as exc:
        print(json.dumps({"status": "rejected", "error": str(exc)}))
        return 1
    except (OSError, ValueError, EOFError, zlib.error):
        print(json.dumps({"status": "rejected", "error": "artifact unavailable or malformed"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
