"""Cross-check implicit interval searches on every compatible filling."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certify import Classes
from check import examples, exhaust
import check
from ranges import equalities


def implicit(m, domains, rows, *, intervals=True):
    if not intervals:
        return check_explicit(m, domains, rows, intervals=False)
    gaps = [(lo, hi - 1, items) for (lo, hi), items in zip(domains, rows, strict=True)]
    out = Classes(m)
    for a, b in equalities(m, gaps):
        out.equate(a, b)
    return out.names()


if __name__ == "__main__":
    # Reuse the fixture generator and positional reference. Only the
    # proposed partition routine changes in these interval panels.
    check_explicit = check.certificate
    check.certificate = implicit
    examples()
    for m, r in ((3,3), (4,4), (5,3)):
        print(json.dumps(dict(labels=m, gaps=r, intervals=True,
                              **exhaust(m,r,True)), sort_keys=True), flush=True)
