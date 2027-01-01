"""Reconstruct the non-calibration guarded chains from the private pinned corpus."""

import itertools
import re
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from prepare import cases


def shape(body):
    triple = re.compile(rb"\s*(<[^>]+>|\?x\d+)\s+<([^>]+)>\s+(<[^>]+>|\?x\d+)\s*\.\s*")
    body = body.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }")
    atoms = []
    while body.strip():
        m = triple.match(body)
        if not m:
            return
        atoms.append(m.groups())
        body = body[m.end() :]
    if len(atoms) != 3:
        return
    for (s, p, x), (u, q, y), (v, g, o) in itertools.permutations(atoms):
        if (
            {s, x, y} == {b"?x1", b"?x2", b"?x3"}
            and u == x
            and s == v
            and o.startswith(b"<")
        ):
            yield (p, q, g, o[1:-1], bytes([s[-1], x[-1], y[-1]]))


selected = {}
for c in cases(Path(sys.argv[2]), "full"):
    if c.category != "multiple_bgps":
        continue
    forms = list(shape(c.query))
    if forms:
        (form,) = forms
        selected[c.number] = (c, form)
if sorted(selected) != [126, 151, 286, 354, 355, 356, 357, 435, 438, 515]:
    raise ValueError("unexpected chain roster")
with open("extra.in", "xb") as requests, open("spec", "xb") as specs:
    for n in sorted(selected.keys() - {151, 435}):
        c, fields = selected[n]
        requests.write(c.key.encode() + b"\t" + c.query + b"\n")
        specs.write(b" ".join([str(n).encode(), *fields]) + b"\n")
