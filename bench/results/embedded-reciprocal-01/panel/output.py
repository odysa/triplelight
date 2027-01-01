from pathlib import Path
import hashlib
from collections import defaultdict
import csv

out = defaultdict(list)
public = []
for line in Path("lexical.err").read_bytes().splitlines(keepends=True):
    if line.startswith(b"request "):
        key = line.split()[1].decode()
    if line.startswith(b"binding "):
        out[key].append(line[8:])
    else:
        public.append(line)
Path("audit.err").write_bytes(b"".join(public))
with open("audit.tsv") as f:
    for r in csv.DictReader(f, delimiter="\t"):
        k = r["key"]
        actual = sorted(out[k])
        expected = sorted(
            Path(k.split("/")[1] + ".ref").read_bytes().splitlines(keepends=True)
        )
        if r["state"] == "ok" and actual != expected:
            raise ValueError(k)
        print(
            k,
            r["state"],
            len(expected),
            len(actual),
            hashlib.sha256(b"".join(expected)).hexdigest(),
            hashlib.sha256(b"".join(actual)).hexdigest(),
        )
