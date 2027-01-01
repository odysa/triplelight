"""Reconstruct the two original SELECTs locally from the pinned source."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vldb" / "wdbench"))
from prepare import cases

full = list(cases(Path(sys.argv[1]), "full"))
assert len(full) == 2658
for n in (151, 435):
    (query,) = [q for q in full if q.key == f"multiple_bgps/{n}"]
    with Path(f"{n}.in").open("xb") as file:
        file.write(query.key.encode() + b"\t" + query.query + b"\n")
