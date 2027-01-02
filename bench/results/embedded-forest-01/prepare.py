import sys
from pathlib import Path
from hashlib import sha256
import csv

sys.path.insert(0, str(Path(sys.argv[2]) / "embedded-full-order-01/products"))
from classify import components

with (
    Path(sys.argv[2]) / "embedded-optional-leaf-01/integrated/integrated.tsv"
).open() as f:
    ledger = {
        r["key"]: r for r in csv.DictReader(f, delimiter="\t") if r["mode"] == "grow"
    }
assert len(ledger) == 240
assert (
    sha256(Path(sys.argv[1]).read_bytes()).hexdigest()
    == "57f29de3ab8197e72920234ac5fc3d65626e7fa209cecdb9e875ddb9c195a4a3"
)
source = dict(row.split("\t", 1) for row in Path(sys.argv[1]).read_text().splitlines())
for key, r in ledger.items():
    q = source[key]
    ts, cs = components(q)
    assert all(p.startswith("<") and a != b for a, p, b in ts)
    names = {t for a, p, b in ts for t in (a, b) if t.startswith("?")}
    assert len(names) <= 7
    print(key, len(ts), len(names), len(cs), r["state"], sha256(q.encode()).hexdigest())
    for triple in ts:
        print(*triple)
