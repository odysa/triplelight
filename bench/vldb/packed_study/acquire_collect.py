"""Run one pinned native test executable. Keep raw failed observations next to the local run."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


PROTOCOL = "1ba563f5dcab41fb0836ab0dde19cccbc55a1045"
SPEC = "disk_index::reader::acquire_probe::registered_acquisitions"
LIMIT = 8 << 20


def check(ok, message):
    if not ok:
        raise ValueError(message)


def decode(raw):
    check(len(raw)<=LIMIT, "oversize diagnostics")
    records = []
    for line in raw.decode("ascii").splitlines():
        tag,*tokens = line.split()
        check(tag == ("acquire" if records else "acquire_index"), "unexpected diagnostic")
        row = {}
        for t in tokens:
            name,v = t.split("=")
            check(name not in row and re.fullmatch("[a-z_]+",name), "duplicate field")
            if name in ("digest","sha"):
                check(re.fullmatch("[0-9a-f]{64}",v), "malformed digest")
            elif name in ("case","arm"):
                check(v in ("owner","first","prefix","center","straddle","last","suffix",
                            "offset","off","copy","split","vector"), "unknown label")
            elif name == "lengths":
                v = [int(x) for x in v.split(",")]
            else:
                check(v.isdecimal(), "non-numeric counter")
                v = int(v)
            row[name] = v
        records.append(row)
    check(len(records) == 1153, "incomplete comparison")
    return records[0],records[1:]


def collect(worker,revision,folder):
    check(re.fullmatch("[0-9a-f]{40}",revision), "revision")
    worker = worker.resolve(strict=True)
    folder.mkdir(mode=0o700)
    identity = dict(protocol=PROTOCOL,revision=revision,worker=sha256(worker.read_bytes()).hexdigest())
    (folder/"build.json").write_text(json.dumps(identity,sort_keys=True)+"\n")
    with (folder/"out").open("xb") as out, (folder/"err").open("xb") as err:
        try:
            code = subprocess.run([worker, "--test-threads=1", "--ignored", "--nocapture", "--exact", SPEC],
                                  stdout=out,stderr=err,timeout=180,env={"TMPDIR":str(folder.resolve())}).returncode
        except subprocess.TimeoutExpired:
            code = 124
    (folder/"status").write_text(f"{code}\n")
    check(code == 0 and b"1 passed" in (folder/"out").read_bytes(), "unsuccessful native worker")
    index,rows = decode((folder/"err").read_bytes())
    data = json.dumps(dict(**identity,index=index,rows=rows),separators=(",",":"),sort_keys=True)
    with (folder/"acquire.json.gz").open("xb") as f, gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0) as g:
        g.write((data+"\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker",type=Path)
    parser.add_argument("revision")
    parser.add_argument("folder",type=Path)
    args = parser.parse_args()
    collect(args.worker,args.revision,args.folder)
