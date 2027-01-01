"""Compare complete sorted bags and export only redacted diagnostic counters."""

from pathlib import Path
import hashlib
import csv

expected = Path("ref").read_bytes().splitlines(keepends=True)
outputs = {}
public = []
for line in Path("new/audit.err").read_bytes().splitlines(keepends=True):
    if line.startswith(b"request "):
        k = line.split()[1].decode()
        outputs[k] = []
    if line.startswith(b"binding "):
        outputs[k].append(line[8:])
    else:
        public.append(line)
Path("audit.err").write_bytes(b"".join(public))
with open("new/audit.tsv") as f:
    data = {r["key"]: r for r in csv.DictReader(f, delimiter="\t")}
for k, rows in [("reference", expected), *outputs.items()]:
    if k in ("multiple_bgps/656", "reverse"):
        if data[k]["state"] != "ok" or sorted(rows) != expected:
            raise ValueError(k)
    elif k != "reference":
        if rows or data[k]["path"] != "general":
            raise ValueError(k)
        continue
    print(k, len(rows), hashlib.sha256(b"".join(sorted(rows))).hexdigest())
