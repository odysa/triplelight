"""Collect one registered staged worker with source, binary and failure logs retained separately."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from acquire_collect import LIMIT, check


SPEC = "disk_index::reader::acquire_probe::scan::scoped::registered_scopes"
PROTOCOL = "d7b8891a762359a6bc9f9888223274b45689ef20"


def fields(line, tag):
    words = line.split()
    check(words and words[0] == tag, "unexpected worker line")
    row = {}
    for element in words[1:]:
        k, v = element.split("=")
        check(re.fullmatch("[a-z_]+", k) and k not in row, "invalid field")
        if k in ("digest", "sha"):
            check(re.fullmatch("[0-9a-f]{64}", v), "invalid digest")
        elif k in ("case", "arm"):
            check(re.fullmatch("[a-z]+", v), "invalid label")
        else:
            check(v.isdecimal(), "non-numeric measurement")
            v = int(v)
        row[k] = v
    return row


def decode(raw):
    check(len(raw) <= LIMIT, "oversize worker log")
    lines = raw.decode("ascii").splitlines()
    check(len(lines) == 2401, "missing worker records")
    return dict(index=fields(lines[0], "scope_index"),
                rows=[(fields(charge, "space"), fields(work, "acquire"))
                      for charge, work in zip(lines[1::2], lines[2::2], strict=True)])


def collect(worker, revision, folder):
    check(re.fullmatch("[0-9a-f]{40}", revision), "invalid revision")
    worker = worker.resolve(strict=True)
    folder.mkdir(mode=0o700)
    identity = dict(protocol=PROTOCOL, revision=revision, worker=sha256(worker.read_bytes()).hexdigest())
    (folder/"build.json").write_text(json.dumps(identity, sort_keys=True) + "\n")
    with (folder/"out").open("xb") as out, (folder/"err").open("xb") as err:
        try:
            code = subprocess.run([worker, "--test-threads=1", "--ignored", "--nocapture", "--exact", SPEC],
                                  stdout=out, stderr=err, timeout=180, env={"TMPDIR": str(folder.resolve())}).returncode
        except subprocess.TimeoutExpired:
            code = 124
    (folder/"status").write_text(f"{code}\n")
    check(not code and b"1 passed" in (folder/"out").read_bytes(), "failed worker")
    check((folder/"err").stat().st_size <= LIMIT, "oversize capture")
    result = dict(**identity, **decode((folder/"err").read_bytes()))
    raw = (json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n").encode()
    check(len(raw) <= LIMIT, "oversize evidence")
    with (folder/"phase.json.gz").open("xb") as f, gzip.GzipFile(
            filename="", mode="wb", fileobj=f, mtime=0) as encoded:
        encoded.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("revision")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    collect(args.worker, args.revision, args.directory)
