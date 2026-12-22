"""Retain the full registered native acquisition and replay trace outside normal crate builds."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from phase_collect import LIMIT, check, fields


SPEC = "disk_index::reader::acquire_probe::scan::scoped::pressure::registered_sequences"
PROTOCOL = "6aae8ac0cec7af2a1b3213e8d1ebd5304554d7a3"


def decode(raw):
    check(len(raw) <= LIMIT, "oversized diagnostics")
    lines = raw.decode("ascii").splitlines()
    check(len(lines) == 5401, "incomplete trace")
    entries = [(fields(plan, "planner"), fields(space, "space"), fields(work, "acquire"))
               for plan, space, work in zip(lines[1::3], lines[2::3], lines[3::3], strict=True)]
    return dict(index=fields(lines[0], "scope_index"), rows=entries)


def collect(worker, revision, target):
    check(re.fullmatch("[a-f0-9]{40}", revision), "unknown source")
    target.mkdir(mode=0o700)
    worker = worker.resolve(strict=True)
    identity = dict(protocol=PROTOCOL, worker=sha256(worker.read_bytes()).hexdigest(), revision=revision)
    (target / "identity.json").write_text(json.dumps(identity, sort_keys=True) + "\n")
    with (target/"out").open("xb") as out, (target/"err").open("xb") as err:
        try:
            status = subprocess.run([worker, "--test-threads=1", "--ignored", "--nocapture", "--exact", SPEC],
                                    stdout=out, stderr=err, timeout=180,
                                    env={"TMPDIR": str(target.resolve())}).returncode
        except subprocess.TimeoutExpired:
            status = 124
    (target / "status").write_text(f"{status}\n")
    check(status == 0 and b"1 passed" in (target/"out").read_bytes(), "failed transfer")
    check((target / "err").stat().st_size <= LIMIT, "oversized log")
    collected = dict(**identity, **decode((target/"err").read_bytes()))
    raw = (json.dumps(collected, sort_keys=True, separators=(",", ":")) + "\n").encode()
    check(len(raw) <= LIMIT, "oversized output")
    with (target/"sequences.json.gz").open("xb") as f, gzip.GzipFile(
            filename="", mode="wb", fileobj=f, mtime=0) as out:
        out.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.worker, args.revision, args.output)
