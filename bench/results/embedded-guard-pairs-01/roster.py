from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from prepare import cases

ids = [344, 354, 345, 356, 147, 151]
requests = {
    c.number: c
    for c in cases(Path(sys.argv[2]), "full")
    if c.category == "multiple_bgps" and c.number in ids
}
with open("family.in", "xb") as out, open("pairs.in", "xb") as audit:
    for i, k in enumerate(ids):
        c = requests[k]
        line = c.key.encode() + b"\t" + c.query + b"\n"
        out.write(line)
        if i % 2 == 0:
            audit.write(line)
