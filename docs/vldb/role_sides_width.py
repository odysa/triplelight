"""Compare the order in the cursor with the order in the map on every paired hub."""

from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path

from . import role_front_width as front, role_implicit_width as width
from .role_costs import require
from .role_guard_native import canonical
from .role_prices import digest


CAPTURE = "b79dd6f2085850881712844a548ad4f6fc411b1e0eb89b3406829245e5b89f42"
INPUTS = "96d1218739e63dc6d1dc63e6976113d63624b93d0bf89b661f48ba3bb5d1556d"
BUILDS = "c94105448880759a9a94e6d995625ee80de90e7140b2bb18695ad958be90acec"


def costs(answer):
    row = json.loads(answer)
    for name in ("ns", "open_ns"):
        del row[name]
    del row["prepare"]["ns"]
    return canonical(row)


def inputs(root):
    files = {}
    builds = {}
    for path in root.iterdir():
        if ".build." in path.name:
            record = json.loads(path.read_bytes())
            for timer in ("build_ns", "load_ns", "persist_ns"):
                del record[timer]
            builds[path.name] = digest(canonical(record))
        elif path.suffix != ".answer":
            files[path.name] = digest(path.read_bytes())
    require(digest(canonical(files)) == INPUTS, "request, triple or image bytes differ")
    require(digest(canonical(builds)) == BUILDS, "non-clock build fields differ")
    return dict(inputs=len(files), builds=len(builds))


def audit(specialized, stored, pack=None):
    reports = {}
    trials = list(product(width.WIDTHS, width.IMAGES, width.DIRECTIONS, front.VARIANTS))
    old = width.load(stored, trials)
    new = width.load(specialized, trials)
    require(old.keys() == new.keys(), "unmatched width answers")
    for name in old:
        require(costs(old[name]) == costs(new[name]), ("non-clock change", name))
    for name, path in (("stored", stored), ("specialized", specialized)):
        if path.is_dir():
            reports[name] = inputs(path)
    baseline = front.audit(stored)
    require(baseline["answers"] == front.CAPTURE, "different control")
    result = width.replay(specialized, pack, front.VARIANTS, front.expected, CAPTURE)
    require(result["answers"] == CAPTURE, "different specialized answers")
    return dict(paired=len(old), totals=result["totals"], stored=baseline["answers"],
                specialized=result["answers"], raw=reports)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("specialized", type=Path)
    p.add_argument("stored", type=Path)
    p.add_argument("--pack", type=Path)
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
